# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""Conditions and actions as scripts use them: with text for parameters."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tuxemon.event.actions.unlock_controls import UnlockControlsAction
from tuxemon.event.conditions.bill_is import BillIsCondition
from tuxemon.event.conditions.has_kennel import HasKennelCondition
from tuxemon.event.conditions.money_is import MoneyIsCondition
from tuxemon.money.manager import MoneyManager
from tuxemon.platform.const.sizes import KENNEL


class Variables(dict):
    has = dict.__contains__

    def get_state(self):
        return dict(self)


@pytest.fixture
def session():
    manager = MoneyManager()
    manager.set_money(100)
    manager.set_bill("rent", 100)
    boxes = MagicMock()
    boxes.has_box.return_value = False
    player = SimpleNamespace(
        name="Red",
        game_variables=Variables(price=150, change="50"),
        money_controller=SimpleNamespace(money_manager=manager),
        monster_boxes=boxes,
    )
    client = MagicMock()
    client.get_npc.return_value = player
    return SimpleNamespace(player=player, client=client)


AMOUNTS = [
    pytest.param("50", True, id="less"),
    pytest.param("100", True, id="exactly"),
    pytest.param("3000", False, id="more"),
    pytest.param("price", False, id="variable_more"),
    pytest.param("change", True, id="variable_text"),
]


@pytest.mark.parametrize("amount,enough", AMOUNTS)
def test_money_is(session, amount, enough):
    condition = MoneyIsCondition("player", "greater_or_equal", amount)
    assert condition.test(session) is enough


@pytest.mark.parametrize("amount,enough", AMOUNTS)
def test_bill_is(session, amount, enough):
    condition = BillIsCondition("player", "rent", "greater_or_equal", amount)
    assert condition.test(session) is enough


def test_kennel_is_empty_before_the_first_pc(session):
    """The kennel is made when a PC is first used."""
    empty = HasKennelCondition("player", KENNEL, "equals", 0)
    some = HasKennelCondition("player", KENNEL, "greater_than", 0)
    assert empty.test(session)
    assert not some.test(session)


def test_unknown_kennel_is_an_error(session):
    condition = HasKennelCondition("player", "attic", "equals", 0)
    with pytest.raises(ValueError):
        condition.test(session)


def test_unlock_controls_that_are_not_locked(session):
    session.client.get_state_by_name.side_effect = ValueError
    UnlockControlsAction().start(session)
    session.client.pop_state.assert_not_called()
