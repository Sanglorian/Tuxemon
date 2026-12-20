# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import logging
import math
from collections import deque
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING

from tuxemon.database.rules import config_combat

if TYPE_CHECKING:
    from tuxemon.menu.alert import AlertManager
    from tuxemon.state.state import State
    from tuxemon.ui.text import TextArea

logger = logging.getLogger(__name__)

# Once a line has finished typing it stays up at least this long, so it can
# be read, before the next line replaces it.
MIN_READ_TIME = 0.75


class WaitForInput:
    """A queued line that sets for itself whether it waits for the player,
    rather than following the manager's ``wait_for_input``."""

    def __init__(self, show: Callable[[], None], wait_for_input: bool):
        self.show = show
        self.wait_for_input = wait_for_input

    def __call__(self) -> None:
        self.show()


class TextAnimationManager:
    """
    Plays the battle's narration one queued line at a time.

    A line stays up for its duration, which only counts down once the dialog
    has finished typing it and never ends less than ``MIN_READ_TIME`` after
    that. A line that waits for input stays up until ``skip`` is called (the
    player pressing the action button). While the combat is paused (a page
    or pop-up waiting on the player) nothing moves on.
    """

    def __init__(self, wait_for_input: bool = False) -> None:
        self.text_queue: deque[tuple[Callable[[], None], float]] = deque()
        self._text_time_left: float = 0
        self._xp_messages: list[str] = []
        # Whether lines wait for the player unless they say otherwise.
        self.wait_for_input = wait_for_input
        # Whether a line is on screen and the narration is holding on it.
        self._showing = False

    @staticmethod
    def compute_text_anim_time(message: str) -> float:
        """
        Compute required time for a text animation.
        """
        return config_combat.action_time + config_combat.letter_time * len(
            message
        )

    def update_text_animation(
        self, dt: float, typing: bool = False, paused: bool = False
    ) -> None:
        """
        Advance the narration.

        Parameters:
            dt: Time since the last update.
            typing: Whether the dialog is still typing, or holding a page.
            paused: Whether the combat is waiting on the player elsewhere.
        """
        if typing:
            # The line isn't all on screen yet: hold it, and once it is,
            # leave it up long enough to be read.
            if self._showing:
                self._text_time_left = max(
                    self._text_time_left - dt, MIN_READ_TIME
                )
            return
        if paused:
            return
        self._text_time_left -= dt
        logger.debug(
            f"Updated animation timer: {self._text_time_left:.2f}s remaining"
        )
        if self._text_time_left > 0:
            return
        self._showing = False
        if self.text_queue:
            next_animation, self._text_time_left = self.text_queue.popleft()
            wait = (
                next_animation.wait_for_input
                if isinstance(next_animation, WaitForInput)
                else self.wait_for_input
            )
            if wait:
                self._text_time_left = math.inf
            logger.debug(
                f"Triggering next animation with duration: {self._text_time_left:.2f}s"
            )
            self._showing = True
            next_animation()

    def is_waiting_for_input(self) -> bool:
        """Whether the line on screen stays up until the player moves on."""
        return self._text_time_left == math.inf

    def skip(self) -> bool:
        """End the line on screen early, at the player's request.

        Returns True if there was a line to end.
        """
        if self._text_time_left <= 0:
            return False
        self._text_time_left = 0
        return True

    def add_text_animation(
        self,
        animation: Callable[..., None],
        duration: float = 0,
        wait_for_input: bool | None = None,
    ) -> None:
        if wait_for_input is not None:
            animation = WaitForInput(animation, wait_for_input)
        self.text_queue.append((animation, duration))
        logger.debug(
            f"Queued new animation. Duration: {duration:.2f}s. Total animations in queue: {len(self.text_queue)}"
        )

    def get_text_animation_time_left(self) -> float:
        return self._text_time_left

    def is_animating(self) -> bool:
        return self._text_time_left > 0 or bool(self.text_queue)

    @property
    def has_pending_xp(self) -> bool:
        """Whether experience messages are batched up but not yet queued."""
        return bool(self._xp_messages)

    def add_xp_message(self, message: str) -> None:
        self._xp_messages.append(message)
        logger.debug(
            f"Added XP message: '{message}'. Total XP messages: {len(self._xp_messages)}"
        )

    def trigger_xp_animation(
        self,
        alert_func: Callable[..., None],
        text_area: TextArea,
        on_shown: Callable[[], None] | None = None,
    ) -> float | None:
        """
        Queue the batched experience messages behind whatever is already
        waiting to be said.

        Parameters:
            on_shown: Called when the message actually reaches the screen,
                which is only once the queue ahead of it has drained. Use it
                for anything that should accompany the message rather than
                race it, such as the EXP bars.
        """
        if not self._xp_messages:
            return None

        combined_message = "\n".join(self._xp_messages)
        duration = self.compute_text_anim_time(combined_message)
        alert = partial(alert_func, combined_message, text_area)

        def show() -> None:
            alert()
            if on_shown is not None:
                on_shown()

        self.add_text_animation(show, duration)
        self._xp_messages.clear()
        return duration


class CombatNotifier:
    """Manages displaying combat messages and handling player input blocking."""

    def __init__(
        self,
        state: State,
        text_anim_manager: TextAnimationManager,
        alert_manager: AlertManager,
        lock_update: bool,
    ):
        self.state = state
        self.text_anim = text_anim_manager
        self.alert_manager = alert_manager
        self._lock_update = lock_update

    def show_message_and_wait_for_input(
        self,
        message: str,
        text_area: TextArea,
        override_lock: bool | None = None,
    ) -> None:
        """
        Displays a combat message and, if configured, pushes a state to wait for player input.
        """
        if not message:
            logger.debug("Attempted to display empty message. Skipping.")
            return

        action_time = self.text_anim.compute_text_anim_time(message)
        logger.debug(
            f"Displaying combat message: '{message}' with duration: {action_time:.2f}s"
        )

        should_lock = (
            override_lock if override_lock is not None else self._lock_update
        )
        self.text_anim.add_text_animation(
            partial(self.alert_manager.alert, message, text_area),
            action_time,
            wait_for_input=should_lock,
        )

    def trigger_xp_and_wait_for_input(
        self,
        text_area: TextArea,
        delay: float = 3.0,
        on_shown: Callable[[], None] | None = None,
    ) -> None:
        """
        Triggers XP animation and schedules input block based on actual animation duration.

        Parameters:
            on_shown: Called when the experience message reaches the screen.
        """

        def trigger_and_block() -> None:
            # Whether it waits for the player is the text queue's call.
            self.text_anim.trigger_xp_animation(
                self.alert_manager.alert,
                text_area,
                on_shown=on_shown,
            )

        self.state.task(trigger_and_block, interval=delay)
