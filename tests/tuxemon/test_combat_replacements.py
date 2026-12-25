# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from tuxemon.states.combat_state import CombatState


class Session:
    """A side with room for two, both of whom have just fainted."""

    def __init__(self, player):
        self.human_players = [player]
        self.active_monsters = []

    def get_available_positions(self, player):
        return 2 - len(self.active_monsters)

    def add_monster_into_play(self, session, player, monster):
        self.active_monsters.append(monster)


def test_both_of_a_pair_are_replaced():
    """Both menus opened at once, and choosing in one closed both."""
    reserves = [
        SimpleNamespace(slug=slug, is_fainted=False)
        for slug in ("agnite", "nut")
    ]
    player = SimpleNamespace(monsters=reserves)
    menus = []
    combat = MagicMock()
    combat.combat_session = Session(player)
    combat.ask_player_for_monster = lambda p: (
        CombatState.ask_player_for_monster(combat, p)
    )
    combat.client.push_state.side_effect = lambda menu: (
        menus.append(menu) or MagicMock()
    )
    combat.client.remove_state_by_name.side_effect = lambda _: menus.clear()

    with patch(
        "tuxemon.states.combat_state.MonsterMenuState",
        side_effect=lambda *_, **options: SimpleNamespace(**options),
    ):
        CombatState._on_monster_needed(combat, player, ask=True)
        for monster in reserves:
            assert len(menus) == 1
            assert menus[0].is_valid_entry(monster)
            menus[0].on_selection(SimpleNamespace(game_object=monster))

    assert menus == []
    assert combat.combat_session.active_monsters == reserves
