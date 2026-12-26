# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from tuxemon.core.effects.healing import HealingEffect
from tuxemon.core.effects.life_share import LifeShareEffect
from tuxemon.core.effects.life_swap import LifeSwapEffect
from tuxemon.core.effects.lifeleech import LifeLeechEffect
from tuxemon.core.effects.photogenesis import PhotogenesisEffect
from tuxemon.core.effects.prop_healing import PropHealingEffect
from tuxemon.core.effects.step_healing import StepHealingEffect


class FakeMonster:
    """Just enough of a monster to be healed or hurt."""

    def __init__(self, current_hp: int, festering: bool) -> None:
        self.name = "Rockitten"
        self.level = 10
        self.steps = 1000
        self.hp = 100
        self.current_hp = current_hp
        self.is_fainted = False
        self.shape = MagicMock()
        self.shape.attributes.hp = 6
        self.status = MagicMock()
        self.status.has_status.side_effect = lambda slug: (
            festering and slug == "festering"
        )

    @property
    def missing_hp(self) -> int:
        return self.hp - self.current_hp

    @property
    def hp_ratio(self) -> float:
        return self.current_hp / self.hp


@pytest.fixture
def tech():
    mock = MagicMock()
    mock.name = "Mending"
    mock.accuracy = 1.0
    mock.healing_power = 1.0
    return mock


def session_targeting(monster):
    session = MagicMock()
    combat = session.client.combat_session
    combat.get_tech_hit.return_value = 0.0
    combat.get_targets.return_value = [monster]
    combat.get_target_monsters.return_value = [monster]
    session.client.map_manager.map_inside = False
    session.time.get_time_variables.return_value.hour = 12
    return session


HEALING_EFFECTS = [
    pytest.param(HealingEffect(), id="healing"),
    pytest.param(PropHealingEffect("own_monster", 0.5), id="prop_healing"),
    pytest.param(
        StepHealingEffect("own_monster", 1.0, 100.0), id="step_healing"
    ),
    pytest.param(PhotogenesisEffect(6, 12, 18), id="photogenesis"),
]


@pytest.mark.parametrize("effect", HEALING_EFFECTS)
def test_festering_blocks_healing_techniques(effect, tech):
    monster = FakeMonster(20, festering=True)
    result = effect.apply_tech_target(
        session_targeting(monster), tech, monster, monster
    )
    assert monster.current_hp == 20
    assert len(result.extras) == 1
    assert result.success is True


@pytest.mark.parametrize("effect", HEALING_EFFECTS)
def test_healing_techniques_work_without_festering(effect, tech):
    monster = FakeMonster(20, festering=False)
    effect.apply_tech_target(
        session_targeting(monster), tech, monster, monster
    )
    assert monster.current_hp > 20


@pytest.mark.parametrize(
    "festering,expected",
    [
        pytest.param(True, 20, id="festering"),
        pytest.param(False, 30, id="healthy"),
    ],
)
def test_lifeleech_does_not_heal_a_festering_leecher(festering, expected):
    leecher = FakeMonster(20, festering)
    host = FakeMonster(50, festering=False)
    status = MagicMock(host=host, linked_monster=leecher)
    LifeLeechEffect(10).apply_status(MagicMock(), status)
    assert host.current_hp == 40
    assert leecher.current_hp == expected


@pytest.mark.parametrize(
    "user_festers,target_festers,expected",
    [
        pytest.param(False, False, (80, 20), id="neither"),
        pytest.param(True, False, (20, 20), id="user"),
        pytest.param(False, True, (80, 20), id="target"),
    ],
)
def test_life_swap_only_lowers_festering_hp(
    tech, user_festers, target_festers, expected
):
    user = FakeMonster(20, user_festers)
    target = FakeMonster(80, target_festers)
    LifeSwapEffect().apply_tech_target(
        session_targeting(target), tech, user, target
    )
    assert (user.current_hp, target.current_hp) == expected


@pytest.mark.parametrize(
    "user_festers,target_festers,expected",
    [
        pytest.param(False, False, (50, 50), id="neither"),
        pytest.param(True, False, (20, 50), id="user"),
        pytest.param(False, True, (50, 50), id="target"),
    ],
)
def test_life_share_only_lowers_festering_hp(
    tech, user_festers, target_festers, expected
):
    user = FakeMonster(20, user_festers)
    target = FakeMonster(80, target_festers)
    LifeShareEffect("target_to_user", "simple").apply_tech_target(
        session_targeting(target), tech, user, target
    )
    assert (user.current_hp, target.current_hp) == expected
