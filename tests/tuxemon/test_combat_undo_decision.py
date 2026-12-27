# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from collections import deque
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tuxemon.combat.action_queue import ActionQueue, EnqueuedAction
from tuxemon.combat.machine import CombatPhase
from tuxemon.item.item import Item
from tuxemon.platform.const import buttons
from tuxemon.platform.events import PlayerInput
from tuxemon.states.combat_menus import MainCombatMenuState
from tuxemon.states.combat_state import CombatState
from tuxemon.technique.technique import Technique
from tuxemon.ui.combat_swap import SwapTracker


def technique(slug):
    return MagicMock(spec=Technique, slug=slug)


@pytest.fixture
def battle():
    """The player's two monsters are choosing; the opponent already has."""
    player, foe = MagicMock(), MagicMock()
    first, second, reserve = MagicMock(), MagicMock(), MagicMock()
    for monster in (first, second, reserve):
        monster.get_owner.return_value = player

    session = SimpleNamespace(
        action_queue=ActionQueue(), swap_tracker=SwapTracker()
    )
    session.action_queue.enqueue(
        EnqueuedAction(foe, technique("ram"), first), 1
    )
    combat = SimpleNamespace(
        phase=CombatPhase.DECISION,
        combat_session=session,
        _decision_queue=deque([first, second]),
        _decision_log=[],
        show_monster_action_menu=MagicMock(),
    )
    return SimpleNamespace(
        combat=combat,
        queue=session.action_queue,
        swaps=session.swap_tracker,
        player=player,
        foe=foe,
        first=first,
        second=second,
        reserve=reserve,
    )


def open_next_menu(battle):
    CombatState.handle_pending_actions(
        battle.combat, battle.combat._decision_queue, 1
    )
    return battle.combat.show_monster_action_menu.call_args.args[0]


def undo(battle):
    return CombatState.undo_last_decision(battle.combat)


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param("technique", id="technique"),
        pytest.param("swap", id="swap"),
        pytest.param("item", id="item"),
    ],
)
def test_undo_drops_only_the_last_choice(battle, kind):
    assert open_next_menu(battle) is battle.first
    if kind == "technique":
        action = EnqueuedAction(battle.first, technique("ram"), battle.foe)
    elif kind == "swap":
        battle.swaps.register(battle.reserve)
        action = EnqueuedAction(
            battle.first, technique("swap"), battle.reserve
        )
    else:
        # items are queued under the trainer, not the monster
        action = EnqueuedAction(
            battle.player, MagicMock(spec=Item, slug="potion"), battle.first
        )
    battle.queue.enqueue(action, 1)
    assert open_next_menu(battle) is battle.second

    assert undo(battle)

    assert [a.user for a in battle.queue.queue] == [battle.foe]
    assert battle.queue.history.count_actions() == 1
    assert battle.swaps.can_swap(battle.reserve)
    assert open_next_menu(battle) is battle.first
    assert open_next_menu(battle) is battle.second


def test_nothing_to_undo_on_the_first_menu(battle):
    open_next_menu(battle)
    assert not undo(battle)
    assert len(battle.queue.queue) == 1


def test_no_undo_once_the_round_is_under_way(battle):
    open_next_menu(battle)
    open_next_menu(battle)
    battle.combat.phase = CombatPhase.ACTION
    assert not undo(battle)


def test_no_undo_into_another_players_choice(battle):
    battle.second.get_owner.return_value = battle.foe
    open_next_menu(battle)
    open_next_menu(battle)
    assert not undo(battle)


def test_back_button_closes_the_menu_after_an_undo():
    menu = SimpleNamespace(combat=MagicMock(), client=MagicMock())
    menu.combat.undo_last_decision.return_value = True
    event = PlayerInput(buttons.B, value=1, hold_time=1)

    assert MainCombatMenuState.process_event(menu, event) is None
    menu.client.remove_state_by_name.assert_called_once_with(
        "MainCombatMenuState"
    )
