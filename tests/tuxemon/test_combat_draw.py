# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from types import SimpleNamespace
from unittest.mock import MagicMock

from tuxemon.combat.combat_context import CombatType
from tuxemon.combat.utils import track_battles
from tuxemon.db import OutputBattle


def test_drawn_trainer_battle_is_recorded():
    """The player isn't among the opponents, which crashed the game."""
    player = SimpleNamespace(
        slug="npc_red",
        is_player=True,
        current_map="taba_town.tmx",
        battle_handler=MagicMock(),
    )
    trainer = SimpleNamespace(slug="spyder_billie", is_player=False)
    session = MagicMock()
    track_battles(
        session,
        OutputBattle.DRAW,
        player,
        [player, trainer],
        turns=5,
        combat_type=CombatType.TRAINER,
    )
    player.battle_handler.record_battle.assert_called_once()
    record = player.battle_handler.record_battle.call_args.kwargs
    assert record["opponent"] == "spyder_billie"
    assert record["outcome"] == OutputBattle.DRAW
