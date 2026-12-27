# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tuxemon.core.asset import init_assets
from tuxemon.core.effects.evolve import EvolveEffect
from tuxemon.database.runtime import db
from tuxemon.db import MonsterModel
from tuxemon.event.actions.evolution import EvolutionAction
from tuxemon.item.item import Item
from tuxemon.monster.evolution_registry import EvolutionRegistry
from tuxemon.monster.monster import Monster
from tuxemon.states.evolution import EvolutionState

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


def use_item(monster, item_slug):
    session = SimpleNamespace(client=monster.get_owner().client)
    return EvolveEffect().apply_item_target(
        session, Item.create(item_slug), monster
    )


def test_every_evolution_item_offers_a_form_it_allows(owner):
    checked = 0
    for slug in db.database["monster"]:
        allowed: dict[str, set[str]] = {}
        for evolution in MonsterModel.lookup(slug, db).evolutions or []:
            for item_slug in evolution.item or {}:
                allowed.setdefault(item_slug, set()).add(
                    evolution.monster_slug
                )
        for item_slug, forms in allowed.items():
            owner.monsters.clear()
            monster = add_monster(owner, slug, 40)
            assert use_item(monster, item_slug).success, (slug, item_slug)
            assert offered(owner) in forms, (slug, item_slug)
            checked += 1
    assert checked


def test_level_up_does_not_offer_an_item_form(owner):
    monster = add_monster(owner, "seirein", 19)
    monster.set_level(20, 19)
    assert monster.waiting_to_evolve
    assert offered(owner) == "spirain"


def test_level_up_replaces_a_stale_pending_form(owner):
    monster = add_monster(owner, "seirein", 19)
    owner.evolution_registry.add_pending(monster.instance_id, "loliferno")
    monster.set_level(20, 19)
    assert offered(owner) == "spirain"


def test_block_evolution_applies_to_evolution_items(owner):
    monster = add_monster(owner, "budaye", 10)
    peace_lily = Item.create("peace_lily")
    session = SimpleNamespace(client=owner.client)
    assert peace_lily.validate_monster(session, monster)

    monster.equip_item(Item.create("elixir_of_life"))
    # the bag won't let it be used on the holder, so it isn't spent
    assert not peace_lily.validate_monster(session, monster)
    # and nothing happens if the effect is reached some other way
    assert not use_item(monster, "peace_lily").success
    assert not monster.waiting_to_evolve
    assert offered(owner) is None


def test_block_evolution_applies_without_an_item(owner):
    monster = add_monster(owner, "seirein", 20)
    monster.equip_item(Item.create("elixir_of_life"))
    monster.waiting_to_evolve = True
    assert offered(owner) is None
    assert not monster.waiting_to_evolve


def test_blocked_form_is_not_offered(owner):
    monster = add_monster(owner, "budaye", 10)
    owner.evolution_registry.block_evolution_forever(
        monster.instance_id, "frondly"
    )
    use_item(monster, "peace_lily")
    assert offered(owner) is None


def test_declining_leaves_nothing_pending(owner):
    monster = add_monster(owner, "budaye", 10)
    use_item(monster, "peace_lily")
    owner.evolution_registry.add_pending(monster.instance_id, "bamboon")
    state = SimpleNamespace(
        is_devolution=False,
        char=owner,
        monster=monster,
        target=SimpleNamespace(slug="frondly"),
        client=owner.client,
    )
    EvolutionState._deny(state)
    assert owner.evolution_registry.get_pending(monster.instance_id) == []
