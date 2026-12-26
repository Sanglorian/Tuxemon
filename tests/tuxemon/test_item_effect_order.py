# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import warnings
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml

from tuxemon.core.core_processor import EffectProcessor
from tuxemon.core.effects.heal import HealEffect
from tuxemon.core.effects.restore import RestoreEffect
from tuxemon.db import ItemCategory

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ITEM_FOLDER = PROJECT_ROOT / "mods/tuxemon/db/item"


def test_restore_comes_before_heal():
    """
    Report items that heal before removing conditions, without failing.

    Festering blocks healing, so items usually remove conditions first.
    """
    reports = []
    for file in sorted(ITEM_FOLDER.glob("*.yaml")):
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
        types = [effect["type"] for effect in data["effects"] or []]
        if {"restore", "heal"} <= set(types):
            if types.index("restore") > types.index("heal"):
                reports.append(f"{data['slug']}: {types}")

    if reports:
        warnings.warn(
            "'heal' comes before 'restore':\n" + "\n".join(reports),
            stacklevel=1,
        )


@pytest.mark.parametrize(
    "statuses",
    [
        pytest.param([], id="no_status"),
        pytest.param(["poison"], id="poison"),
        pytest.param(["festering"], id="festering"),
    ],
)
def test_cureall_heals_and_removes_the_status(statuses):
    statuses = list(statuses)
    monster = MagicMock(hp=100, current_hp=20, is_fainted=False)
    monster.status.has_status.side_effect = lambda slug: slug in statuses
    monster.status.clear_status.side_effect = lambda _: statuses.clear()

    data = yaml.safe_load(
        (ITEM_FOLDER / "cureall.yaml").read_text(encoding="utf-8")
    )
    builders = {
        "restore": RestoreEffect,
        "heal": lambda amount, kind: HealEffect(float(amount), kind),
    }
    effects = [
        builders[effect["type"]](*effect.get("parameters", []))
        for effect in data["effects"]
    ]
    item = MagicMock(category=ItemCategory.POTION)
    item.name = "Cureall"

    result = EffectProcessor(effects).process_item(MagicMock(), item, monster)

    assert result.success is True
    assert result.extras == []
    assert statuses == []
    assert monster.current_hp == 100
