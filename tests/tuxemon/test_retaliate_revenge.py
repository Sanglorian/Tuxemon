# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from tuxemon import formula
from tuxemon.core.effects.damage import DamageEffect
from tuxemon.core.effects.retaliate import (
    store_retaliate_damage,
    take_retaliate_bonus,
)
from tuxemon.core.effects.revenge import RevengeEffect
from tuxemon.db import EffectPhase, Range
from tuxemon.monster.monster import Monster
from tuxemon.technique.technique import Technique


def monster_with_status(slug: str | None, stored: int = 0) -> MagicMock:
    monster = MagicMock()
    if slug is None:
        monster.status.current_status = None
    else:
        status = MagicMock()
        status.slug = slug
        status.stored_damage = stored
        status.host = monster
        monster.status.current_status = status
    return monster


def test_retaliate_stores_damage_taken():
    attacker = monster_with_status(None)
    defender = monster_with_status("retaliate")

    store_retaliate_damage(attacker, defender, 7)
    store_retaliate_damage(attacker, defender, 5)

    assert defender.status.current_status.stored_damage == 12


@pytest.mark.parametrize(
    "slug",
    [
        pytest.param(None, id="no_status"),
        pytest.param("poison", id="poison"),
    ],
)
def test_other_statuses_store_nothing(slug):
    defender = monster_with_status(slug)
    store_retaliate_damage(monster_with_status(None), defender, 7)
    if slug:
        assert defender.status.current_status.stored_damage == 0


def test_self_damage_is_not_stored():
    defender = monster_with_status("retaliate")
    store_retaliate_damage(defender, defender, 7)
    assert defender.status.current_status.stored_damage == 0


def test_bonus_is_returned_once_and_status_removed():
    user = monster_with_status("retaliate", stored=20)
    session = MagicMock()

    assert take_retaliate_bonus(session, user) == 20
    user.status.clear_status.assert_called_once_with(session)


def test_no_bonus_without_retaliate():
    user = monster_with_status("poison", stored=20)
    assert take_retaliate_bonus(MagicMock(), user) == 0
    user.status.clear_status.assert_not_called()


def test_damage_effect_adds_stored_damage(monkeypatch):
    monkeypatch.setattr(
        formula, "simple_damage_calculate", lambda *a, **k: (10, 1.0)
    )
    user = monster_with_status("retaliate", stored=15)
    target = monster_with_status(None)
    target.current_hp = 100
    tech = MagicMock()
    tech.accuracy = 1.0
    session = MagicMock()
    combat = session.client.combat_session
    combat.get_tech_hit.return_value = 0.5
    combat.get_targets.return_value = [target]
    combat.get_own_monsters.return_value = [target]

    result = DamageEffect().apply_tech_target(session, tech, user, target)

    assert result.damage == 25
    assert target.current_hp == 75
    assert len(result.extras) == 1
    user.status.clear_status.assert_called_once()


def test_damage_effect_no_message_without_bonus(monkeypatch):
    monkeypatch.setattr(
        formula, "simple_damage_calculate", lambda *a, **k: (10, 1.0)
    )
    user = monster_with_status("retaliate", stored=0)
    target = monster_with_status(None)
    target.current_hp = 100
    tech = MagicMock()
    tech.accuracy = 1.0
    session = MagicMock()
    combat = session.client.combat_session
    combat.get_tech_hit.return_value = 0.5
    combat.get_targets.return_value = [target]
    combat.get_own_monsters.return_value = [target]

    result = DamageEffect().apply_tech_target(session, tech, user, target)

    assert result.damage == 10
    assert result.extras == []


def test_revenge_counters_once_then_is_removed(monkeypatch):
    monkeypatch.setattr(
        "tuxemon.core.effects.revenge.simple_damage_calculate",
        lambda *a, **k: (10, 1.0),
    )
    host = MagicMock(spec=Monster)
    host.instance_id = "host"
    host.hp = 100
    host.current_hp = 50
    host.status = MagicMock()
    attacker = MagicMock(spec=Monster)
    attacker.current_hp = 80
    attacker.is_fainted = False
    tech = MagicMock(spec=Technique)
    tech.range = Range.melee
    tech.hit = True
    action = MagicMock()
    action.method = tech
    action.user = attacker
    action.target = host

    session = MagicMock()
    session.client.combat_session.action_queue.get_last_action.return_value = (
        action
    )
    status = MagicMock()
    status.host = host
    status.has_phase.side_effect = lambda p: p == EffectPhase.PERFORM_STATUS

    result = RevengeEffect().apply_status(session, status)

    assert result.success
    assert attacker.current_hp == 70
    assert host.current_hp == 60
    host.status.clear_status.assert_called_once_with(session)
