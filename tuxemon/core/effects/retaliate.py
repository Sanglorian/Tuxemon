# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from tuxemon.core.core_effect import CoreEffect, StatusEffectResult
from tuxemon.locale.locale import T

if TYPE_CHECKING:
    from tuxemon.monster.monster import Monster
    from tuxemon.session import Session
    from tuxemon.status.status import Status

RETALIATE = "retaliate"


def store_retaliate_damage(
    attacker: Monster, defender: Monster, damage: int
) -> None:
    """
    Adds damage the defender takes to its stored retaliate damage, if it
    has the retaliate status. Called whenever combat damage is logged.
    """
    status = defender.status.current_status
    if (
        status
        and status.slug == RETALIATE
        and attacker is not defender
        and damage > 0
    ):
        status.stored_damage += damage


def take_retaliate_bonus(session: Session, user: Monster) -> int:
    """
    Returns the user's stored retaliate damage and removes the status, so
    the stored damage is added to this attack only. Returns 0 if the user
    does not have the retaliate status.
    """
    status = user.status.current_status
    if not status or status.slug != RETALIATE:
        return 0
    bonus = status.stored_damage
    user.status.clear_status(session)
    session.client.event_bus.publish("status_applied")
    return bonus


def retaliate_message(user: Monster, bonus: int) -> list[str]:
    """
    Returns the battle message for a retaliate bonus, as a list to add to
    a technique's extras. Empty when there was no bonus.
    """
    if bonus <= 0:
        return []
    return [T.format("combat_state_retaliate_bonus", {"user": user.name})]


@dataclass
class RetaliateEffect(CoreEffect):
    """
    Applies the "retaliate" status effect.

    This effect causes the host monster to retaliate against attackers by
    accumulating damage taken between entering the retaliate state and the
    next time the host deals damage. The accumulated damage is then added
    to the host's next attack, dealing additional damage to the attacker.
    After the retaliatory strike, the accumulated damage is reset.

    The damage is stored by ``store_retaliate_damage`` when combat damage
    is logged, and added by the ``damage`` and ``splash`` effects through
    ``take_retaliate_bonus``, which also removes the status.

    **Example**

    .. code-block:: json

        "effects": [
            "retaliate"
        ]
    """

    name = "retaliate"

    def apply_status(
        self, session: Session, status: Status
    ) -> StatusEffectResult:
        # Nothing happens at the end of the round: the work is done when
        # the host is hit and when the host next deals damage.
        return StatusEffectResult(name=status.name, success=False)
