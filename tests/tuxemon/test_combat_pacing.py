# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""How the battle's narration waits for typing, reading and the player."""

from unittest.mock import MagicMock

import pygame
import pytest
from pygame.font import Font

from tuxemon.ui.combat_bar import PROMPT_BOTTOMRIGHT
from tuxemon.ui.combat_notifier import (
    MIN_READ_TIME,
    CombatNotifier,
    TextAnimationManager,
)
from tuxemon.ui.continue_prompt import (
    PROMPT_FADE_TIME,
    ContinuePrompt,
)


@pytest.fixture
def manager():
    return TextAnimationManager()


def test_line_waits_while_dialog_is_typing(manager):
    fn1, fn2 = MagicMock(), MagicMock()
    manager.add_text_animation(fn1, 1.0)
    manager.add_text_animation(fn2, 1.0)
    manager.update_text_animation(0.01)
    fn1.assert_called_once()
    # The line's time runs out while it is still being typed.
    manager.update_text_animation(5.0, typing=True)
    fn2.assert_not_called()
    assert manager.is_animating() is True


def test_line_is_left_up_to_read_after_typing(manager):
    fn1, fn2 = MagicMock(), MagicMock()
    manager.add_text_animation(fn1, 1.0)
    manager.add_text_animation(fn2, 1.0)
    manager.update_text_animation(0.01)
    manager.update_text_animation(5.0, typing=True)
    # Typing has just finished: the line stays up for MIN_READ_TIME.
    manager.update_text_animation(MIN_READ_TIME / 2)
    fn2.assert_not_called()
    manager.update_text_animation(MIN_READ_TIME)
    fn2.assert_called_once()


def test_zero_duration_line_still_gets_read_time(manager):
    fn1, fn2 = MagicMock(), MagicMock()
    manager.add_text_animation(fn1, 0)
    manager.add_text_animation(fn2, 0)
    manager.update_text_animation(0.01)
    manager.update_text_animation(0.5, typing=True)
    manager.update_text_animation(MIN_READ_TIME / 2)
    fn2.assert_not_called()
    manager.update_text_animation(MIN_READ_TIME)
    fn2.assert_called_once()


def test_nothing_starts_while_paused(manager):
    fn = MagicMock()
    manager.add_text_animation(fn, 1.0)
    manager.update_text_animation(0.01, paused=True)
    fn.assert_not_called()
    manager.update_text_animation(0.01)
    fn.assert_called_once()


def test_nothing_starts_while_dialog_busy(manager):
    fn = MagicMock()
    manager.add_text_animation(fn, 0)
    manager.update_text_animation(0.01, typing=True)
    fn.assert_not_called()


def test_line_waiting_for_input_holds_until_skipped(manager):
    fn1, fn2 = MagicMock(), MagicMock()
    manager.add_text_animation(fn1, 1.0, wait_for_input=True)
    manager.add_text_animation(fn2, 1.0)
    manager.update_text_animation(0.01)
    manager.update_text_animation(10.0)
    fn2.assert_not_called()
    assert manager.is_waiting_for_input() is True
    assert manager.skip() is True
    assert manager.is_waiting_for_input() is False
    manager.update_text_animation(0.01)
    fn2.assert_called_once()


def test_wait_for_input_default_comes_from_manager():
    manager = TextAnimationManager(wait_for_input=True)
    fn1, fn2 = MagicMock(), MagicMock()
    manager.add_text_animation(fn1, 1.0)
    manager.add_text_animation(fn2, 1.0, wait_for_input=False)
    manager.update_text_animation(0.01)
    assert manager.is_waiting_for_input() is True
    manager.skip()
    manager.update_text_animation(0.01)
    fn2.assert_called_once()
    assert manager.is_waiting_for_input() is False


def test_queued_lines_stay_callable_pairs(manager):
    """Lines queue as (callback, duration), whatever they wait for."""
    fn = MagicMock()
    manager.add_text_animation(fn, 1.5, wait_for_input=True)
    anim, duration = manager.text_queue[0]
    assert duration == 1.5
    anim()
    fn.assert_called_once()


def test_skip_ends_timed_line_early(manager):
    fn1, fn2 = MagicMock(), MagicMock()
    manager.add_text_animation(fn1, 10.0)
    manager.add_text_animation(fn2, 1.0)
    manager.update_text_animation(0.01)
    assert manager.skip() is True
    manager.update_text_animation(0.01)
    fn2.assert_called_once()


def test_skip_without_line_returns_false(manager):
    assert manager.skip() is False


def test_xp_messages_follow_the_manager_wait():
    state = MagicMock()
    notifier = CombatNotifier(
        state=state,
        text_anim_manager=TextAnimationManager(wait_for_input=True),
        alert_manager=MagicMock(),
        lock_update=True,
    )
    notifier.text_anim.add_xp_message("XP +10")
    notifier.trigger_xp_and_wait_for_input(MagicMock(), delay=1.0)
    trigger = state.task.call_args[0][0]
    trigger()
    # Only the delayed trigger was scheduled: no input-blocking state.
    assert state.task.call_count == 1
    notifier.text_anim.update_text_animation(0.01)
    assert notifier.text_anim.is_waiting_for_input() is True


def test_prompt_fades_in():
    pygame.font.init()
    prompt = ContinuePrompt(font=Font(None, 16), scale=2)
    prompt.update_prompt(0.01, waiting=False)
    assert prompt.visible is False

    # It starts fading in as soon as a line is waiting.
    prompt.update_prompt(PROMPT_FADE_TIME / 2, waiting=True)
    assert prompt.visible is True
    assert 0 < prompt.image.get_alpha() < 255

    # Then it stays, fully shown, rather than blinking.
    for _ in range(10):
        prompt.update_prompt(PROMPT_FADE_TIME, waiting=True)
        assert prompt.visible is True
    assert prompt.image.get_alpha() == 255

    # It goes as soon as the player moves on, and starts over next time.
    prompt.update_prompt(0.01, waiting=False)
    assert prompt.visible is False
    prompt.update_prompt(0.01, waiting=True)
    assert 0 < prompt.image.get_alpha() < 255


def test_prompt_sits_in_the_bottom_right_of_the_box():
    pygame.font.init()
    prompt = ContinuePrompt(font=Font(None, 16), scale=3)
    right, bottom = PROMPT_BOTTOMRIGHT
    assert prompt.rect.bottomright == (right * 3, bottom * 3)


def test_dismissing_a_line_clears_the_box(manager):
    from tuxemon.states.combat_state import CombatState

    manager.wait_for_input = True
    manager.add_text_animation(MagicMock(), 1.0)
    manager.update_text_animation(0.01)
    combat = MagicMock(text_anim=manager)
    combat.text_area.text = "Rockitten fainted!"

    assert CombatState.dismiss_line(combat) is True
    assert combat.text_area.text == ""
    assert manager.is_waiting_for_input() is False


def test_dismissing_with_no_line_leaves_the_box(manager):
    from tuxemon.states.combat_state import CombatState

    combat = MagicMock(text_anim=manager)
    combat.text_area.text = "What will Rockitten do?"

    assert CombatState.dismiss_line(combat) is False
    assert combat.text_area.text == "What will Rockitten do?"
