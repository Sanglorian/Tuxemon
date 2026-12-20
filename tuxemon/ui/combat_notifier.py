# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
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


@dataclass
class TextBeat:
    """One step of the battle's narration.

    ``show`` puts the step on screen: usually a line of dialog, sometimes
    with the visuals that go with it (a monster fainting) or a pop-up.
    """

    show: Callable[[], object]
    duration: float = 0.0
    wait_for_input: bool = False


class TextAnimationManager:
    """
    Plays the battle's narration one beat at a time.

    A beat ends once its duration has passed, the dialog has finished
    typing its text and that text has been up for ``MIN_READ_TIME``; or,
    for a beat that waits for input, when the player presses the action
    button (see ``skip``). While the dialog is typing, or the combat is
    paused (a page or pop-up waiting on the player), no new beat starts.
    """

    def __init__(self, wait_for_input: bool = False) -> None:
        self.text_queue: deque[TextBeat] = deque()
        # Whether beats wait for the player by default.
        self.wait_for_input = wait_for_input
        self._current: TextBeat | None = None
        self._text_time_left: float = 0
        self._read_time_left: float = 0
        self._xp_messages: list[str] = []
        self._xp_followups: list[Callable[[], object]] = []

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
            typing: Whether the dialog is still typing (or holding) text.
            paused: Whether the combat is waiting on the player elsewhere.
        """
        if self._current is not None:
            self._text_time_left -= dt
        if typing:
            # The reading time starts once the text is all on screen.
            self._read_time_left = MIN_READ_TIME
            return
        if paused:
            return
        if self._current is not None:
            self._read_time_left -= dt
            if (
                self._current.wait_for_input
                or self._text_time_left > 0
                or self._read_time_left > 0
            ):
                return
            self._current = None
        if self.text_queue:
            self._start(self.text_queue.popleft())

    def _start(self, beat: TextBeat) -> None:
        logger.debug(f"Starting text beat with duration: {beat.duration:.2f}s")
        self._current = beat
        self._text_time_left = beat.duration
        self._read_time_left = 0
        beat.show()

    def skip(self) -> bool:
        """End the current beat early, at the player's request.

        Returns True if there was a beat to end.
        """
        if self._current is None:
            return False
        self._current = None
        return True

    def add_text_animation(
        self,
        animation: Callable[..., object],
        duration: float = 0,
        wait_for_input: bool | None = None,
    ) -> None:
        if wait_for_input is None:
            wait_for_input = self.wait_for_input
        self.text_queue.append(TextBeat(animation, duration, wait_for_input))
        logger.debug(
            f"Queued new animation. Duration: {duration:.2f}s. Total animations in queue: {len(self.text_queue)}"
        )

    def get_text_animation_time_left(self) -> float:
        return self._text_time_left

    def is_animating(self) -> bool:
        return self._current is not None or bool(self.text_queue)

    def add_xp_message(self, message: str) -> None:
        self._xp_messages.append(message)
        logger.debug(
            f"Added XP message: '{message}'. Total XP messages: {len(self._xp_messages)}"
        )

    def add_xp_followup(self, followup: Callable[[], object]) -> None:
        """Queue something (such as a level-up pop-up) to come once the
        XP messages have been read."""
        self._xp_followups.append(followup)

    def trigger_xp_animation(
        self,
        alert_func: Callable[..., None],
        text_area: TextArea,
        wait_for_input: bool | None = None,
    ) -> float | None:
        duration: float | None = None
        if self._xp_messages:
            combined_message = "\n".join(self._xp_messages)
            duration = self.compute_text_anim_time(combined_message)
            timed_text_animation = partial(
                alert_func, combined_message, text_area
            )
            self.add_text_animation(
                timed_text_animation, duration, wait_for_input
            )
            self._xp_messages.clear()
        for followup in self._xp_followups:
            self.add_text_animation(followup, 0, wait_for_input=False)
        self._xp_followups.clear()
        return duration


class CombatNotifier:
    """Queues combat messages, waiting for the player where configured."""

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
        Queues a combat message; if configured, it stays up until the
        player presses the action button.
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
        self, text_area: TextArea, delay: float = 3.0
    ) -> None:
        """
        Queues the XP messages (and any level-up pop-ups) after ``delay``.
        """

        def trigger() -> None:
            self.text_anim.trigger_xp_animation(
                self.alert_manager.alert,
                text_area,
                wait_for_input=self._lock_update,
            )

        self.state.task(trigger, interval=delay)
