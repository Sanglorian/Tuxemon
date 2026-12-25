# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""When both sides run out of monsters, the last one to do so wins."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tuxemon.combat.machine import CombatMachine, CombatPhase
from tuxemon.combat.session import CombatSession
from tuxemon.db import OutputBattle
from tuxemon.states.combat_state import CombatState


def make_trainer(slug, is_player=False):
    return SimpleNamespace(
        slug=slug,
        is_player=is_player,
        monsters=[SimpleNamespace(owner=slug)],
        party=SimpleNamespace(is_fainted=False),
    )


@pytest.fixture
def player():
    return make_trainer("npc_red", is_player=True)


@pytest.fixture
def rival():
    return make_trainer("rival")


@pytest.fixture
def combat(player, rival):
    session = CombatSession()
    session.set_players([player, rival])
    return session


def next_phase(combat):
    return CombatMachine(combat).determine_next_phase(
        CombatPhase.RESOLVE_MATCH
    )


@pytest.mark.parametrize(
    "player_first",
    [pytest.param(True, id="player_first"), pytest.param(False, id="last")],
)
def test_last_to_faint_wins(combat, player, rival, player_first):
    first, last = (player, rival) if player_first else (rival, player)
    first.party.is_fainted = True
    combat.track_defeats()
    assert combat.tie_winner is None
    last.party.is_fainted = True
    combat.track_defeats()
    assert combat.tie_winner is last
    assert next_phase(combat) == CombatPhase.HAS_WINNER


@pytest.mark.parametrize(
    "by_player",
    [pytest.param(True, id="player"), pytest.param(False, id="rival")],
)
def test_sacrificing_the_last_monster_loses(combat, player, rival, by_player):
    user, other = (player, rival) if by_player else (rival, player)
    player.party.is_fainted = rival.party.is_fainted = True
    combat.track_defeats(user.monsters[0])
    assert combat.tie_winner is other


def test_revived_side_did_not_go_first(combat, player, rival):
    player.party.is_fainted = True
    combat.track_defeats()
    player.party.is_fainted = False
    rival.party.is_fainted = True
    combat.track_defeats()
    player.party.is_fainted = True
    combat.track_defeats()
    assert combat.tie_winner is player


def test_saved_monster_does_not_count_as_gone(combat, player, rival):
    """An effect such as diehard brings it back before the next action."""
    player.party.is_fainted = True
    combat.track_defeats()
    player.party.is_fainted = False
    state = MagicMock(combat_session=combat)
    CombatState.check_party_hp(state)
    player.party.is_fainted = rival.party.is_fainted = True
    combat.track_defeats(rival.monsters[0])
    assert combat.tie_winner is player


def test_two_trainers_can_still_draw(combat, player, rival):
    player.is_player = False
    player.party.is_fainted = rival.party.is_fainted = True
    combat.track_defeats()
    assert combat.tie_winner is None
    assert next_phase(combat) == CombatPhase.DRAW_MATCH


def test_next_battle_starts_afresh(combat, player, rival):
    player.party.is_fainted = rival.party.is_fainted = True
    combat.track_defeats()
    combat.reset()
    assert combat.tie_winner is None


def test_tie_is_recorded_as_won_and_lost(combat, player, rival):
    rival.party.is_fainted = True
    combat.track_defeats()
    player.party.is_fainted = True
    combat.track_defeats()
    state = MagicMock(combat_session=combat)
    state.track_battle_results.return_value = ""
    CombatState.transition_phase(state, CombatPhase.HAS_WINNER)
    results = [call.args for call in state.track_battle_results.mock_calls]
    assert (OutputBattle.WON, [player], [rival]) in results
    assert (OutputBattle.LOST, [rival], [player]) in results
    state.event_bus.publish.assert_called_once_with(
        "play_music_combat", monster=rival.monsters[0]
    )


def test_end_of_round_effects_come_in_no_fixed_order(monkeypatch, combat):
    """The same side would otherwise win every tie."""
    order = []
    monsters = [MagicMock(slug="mine"), MagicMock(slug="theirs")]
    for monster in monsters:
        monster.status.get_statuses.return_value = [MagicMock()]
    combat.field_monsters = SimpleNamespace(active_monsters=monsters)
    monkeypatch.setattr(
        combat, "enqueue_action", lambda _, status, m: order.append(m.slug)
    )
    first = set()
    for _ in range(100):
        order.clear()
        combat.apply_statuses(MagicMock())
        assert sorted(order) == ["mine", "theirs"]
        first.add(order[0])
    assert first == {"mine", "theirs"}
