# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import traceback

from tuxemon.cli.clicommand import CLICommand
from tuxemon.cli.context import InvokeContext
from tuxemon.cli.exceptions import ParseError
from tuxemon.cli.parser import parse

# The trainer the player fights. Its own party is replaced by the monsters
# given on the command line.
OPPONENT = "npc_test"
DEFAULT_OPPONENT_MONSTERS = ("bigfin:9", "bamboon:8")
# Added to the player's party when it has fewer than two monsters that can
# fight, since a 2 vs 2 battle needs two on each side.
FILLER_MONSTER = ("rockitten", 10)
DEFAULT_LEVEL = 10
DEFAULT_ENVIRONMENT = "grass"


def parse_monster(text: str) -> tuple[str, int]:
    """Read ``slug`` or ``slug:level``."""
    slug, _, level = text.partition(":")
    if not slug:
        raise ParseError
    try:
        return slug, int(level) if level else DEFAULT_LEVEL
    except ValueError:
        raise ParseError


class DoubleBattleCommand(CLICommand):
    """Start a 2 vs 2 trainer battle against chosen monsters."""

    name = "double_battle"
    description = (
        "Start a 2 vs 2 battle. Optionally name the opponent's monsters as "
        "slug or slug:level (default: bigfin:9 bamboon:8)."
    )
    example = "double_battle bigfin:9 bamboon:8"

    def invoke(self, ctx: InvokeContext, line: str) -> None:
        """
        Start a double battle.

        Parameters:
            ctx: Contains references to parts of the game and CLI interface.
            line: Complete text as entered into the prompt.
        """
        names = parse(line) or list(DEFAULT_OPPONENT_MONSTERS)
        if len(names) < 2:
            print("A double battle needs two opponent monsters.")
            raise ParseError
        opponents = [parse_monster(name) for name in names]

        client = ctx.session.client
        # The prompt runs on its own thread; game changes go to the main
        # thread, and each action is started without waiting for it.
        client.queue_command(lambda: self._start(ctx, opponents))

    def _start(
        self, ctx: InvokeContext, opponents: list[tuple[str, int]]
    ) -> None:
        session = ctx.session
        client = session.client
        player = session.player

        def action(name: str, *args: object) -> None:
            client.event_engine.execute_action(name, list(args), True)

        def run() -> None:
            if client.environment_manager.get_active_environment() is None:
                action("set_environment", DEFAULT_ENVIRONMENT)

            fighters = [m for m in player.monsters if not m.is_fainted]
            for _ in range(2 - len(fighters)):
                slug, level = FILLER_MONSTER
                action("add_monster", slug, level)
                print(f"Added {slug} (level {level}) to your party.")

            # Start from a fresh opponent each time.
            if client.npc_manager.npc_exists(OPPONENT):
                action("remove_npc", OPPONENT)
            # Off in the corner, as wild encounters place their trainer.
            action("create_npc", OPPONENT, 0, 0)
            opponent = client.get_npc(OPPONENT)
            if opponent is None:
                print(f"Could not create {OPPONENT}.")
                return
            opponent.monsters.clear()
            for slug, level in opponents:
                action("add_monster", slug, level, OPPONENT)

            action("start_double_battle", OPPONENT)

        try:
            run()
        except Exception:
            traceback.print_exc()
