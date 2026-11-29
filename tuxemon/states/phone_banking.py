# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu
from pygame_menu.widgets.selection.highlight import HighlightSelection

from tuxemon.locale.locale import T
from tuxemon.menu.formatter import CurrencyFormatter
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    APP_MARGIN,
    ARBATA_COMPACT_MARGIN,
    add_pixel_title,
    finish_pixel_menu,
    pixel_box_selection,
    setup_pixel_app,
    uses_arbata,
)
from tuxemon.platform.const.graphics import BG_PHONE_BANKING
from tuxemon.tools import open_choice_dialog, open_dialog
from tuxemon.ui.menu_options import MenuOptions, create_choice_options

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC


# With Arbata, in nominal px: space between the balances and the
# operations, and extra space between operations (beyond the 14 px line
# the balances are apart), so the selected one's box clears the next.
_GAP = 4
_BUTTON_GAP = 2


class NuPhoneBanking(PygameMenuState):
    name: ClassVar[str] = "NuPhoneBanking"

    def _deposit(self, amount: int) -> None:
        mm = self.char.money_controller.money_manager
        mm.deposit_to_bank(amount)
        mm.remove_money(amount)
        self.client.remove_state_by_name("NuPhoneBanking")

    def _withdraw(self, amount: int) -> None:
        mm = self.char.money_controller.money_manager
        mm.withdraw_from_bank(amount)
        mm.add_money(amount)
        self.client.remove_state_by_name("NuPhoneBanking")

    def _pay(self, amount: int, bill_name: str) -> None:
        mm = self.char.money_controller.money_manager
        mm.pay_bill_with_money(bill_name, amount)
        self.client.remove_state_by_name("NuPhoneBanking")

    def _e_pay(self, amount: int, bill_name: str) -> None:
        mm = self.char.money_controller.money_manager
        mm.pay_bill_with_deposit(bill_name, amount)
        self.client.remove_state_by_name("NuPhoneBanking")

    def _open_amount_picker(
        self,
        max_value: int,
        callback: Callable[[int], None],
        title: str,
    ) -> None:
        if max_value <= 0:
            msg = T.format("no_money_operation", {"operation": title})
            open_dialog(self.client, [msg], dialog_speed="max")
            return

        self.client.push_state(
            "NumberPickerState",
            min_value=0,
            max_value=max_value,
            callback=callback,
            title=title,
            step=100,
            escape_key_exits=True,
        )

    def _select_bill(self, op: str) -> None:
        mm = self.char.money_controller.money_manager

        bills = {
            key: entry.amount
            for key, entry in mm.bills.items()
            if entry.amount > 0
        }

        if not bills:
            msg = T.format(
                "no_money_operation", {"operation": T.translate(op)}
            )
            open_dialog(self.client, [msg], dialog_speed="max")
            return

        actions = {
            key: (lambda k=key: self._select_bill_amount(op, k))
            for key in bills
        }

        options = create_choice_options(actions)
        for opt in options:
            opt.display_text = T.translate(opt.key)

        menu = MenuOptions(options)
        open_choice_dialog(self.client, menu, escape_key_exits=True)

    def _select_bill_amount(self, op: str, bill_name: str) -> None:
        mm = self.char.money_controller.money_manager

        if op == "pay":
            max_value = mm.get_money()

            def callback(amount: int) -> None:
                return self._pay(amount, bill_name)
        else:
            max_value = mm.get_bank_balance()

            def callback(amount: int) -> None:
                return self._e_pay(amount, bill_name)

        self._open_amount_picker(
            max_value=max_value,
            callback=callback,
            title=T.translate(op),
        )

    def add_menu_items(self, menu: Menu) -> None:
        mm = self.char.money_controller.money_manager
        bank_account = mm.get_bank_balance()
        wallet_player = mm.get_money()

        formatter = CurrencyFormatter()
        lines = [
            (
                "wallet",
                f"{T.translate('wallet')}: {formatter.format(wallet_player)}",
            ),
            (
                "bank",
                f"{T.translate('bank')}: {formatter.format(bank_account)}",
            ),
        ]
        # Bills
        for key, entry in mm.bills.items():
            if entry.amount > 0:
                lines.append((key, f"{T.translate(key)}: {entry.amount}"))

        has_bills = any(entry.amount > 0 for entry in mm.bills.values())

        # (button id, label, action, shown)
        operations: list[tuple[str, str, Callable[[], None], bool]] = [
            (
                "deposit",
                T.translate("deposit").upper(),
                lambda: self._open_amount_picker(
                    max_value=wallet_player,
                    callback=self._deposit,
                    title=T.translate("deposit"),
                ),
                wallet_player > 0,
            ),
            (
                "withdraw",
                T.translate("withdraw").upper(),
                lambda: self._open_amount_picker(
                    max_value=bank_account,
                    callback=self._withdraw,
                    title=T.translate("withdraw"),
                ),
                bank_account > 0,
            ),
            (
                "pay",
                T.translate("pay").upper(),
                lambda: self._select_bill("pay"),
                has_bills and wallet_player > 0,
            ),
            (
                "e_pay",
                T.translate("e_pay").upper(),
                lambda: self._select_bill("e_pay"),
                has_bills and bank_account > 0,
            ),
        ]

        if self.pixel_perfect:
            self._add_pixel_items(menu, lines, operations)
            return

        for label_id, text in lines:
            menu.add.label(
                text, label_id=label_id, font_size=self.font_type.small
            )

        for button_id, title, action, shown in operations:
            if not shown:
                continue
            menu.add.vertical_margin(25)
            menu.add.button(
                title,
                action,
                button_id=button_id,
                font_size=self.font_type.small,
                selection_effect=HighlightSelection(),
            )

        menu.set_title(T.translate("app_banking")).center_content()

    def _add_pixel_items(
        self,
        menu: Menu,
        lines: list[tuple[str, str]],
        operations: list[tuple[str, str, Callable[[], None], bool]],
    ) -> None:
        """Add the balances, then the operations, with Arbata.

        The balances are a line apart (the theme's compact spacing), and
        the operations a little more, under a little space; the selected
        operation is boxed.
        """
        scale = self.scale
        for label_id, text in lines:
            menu.add.label(text, label_id=label_id)

        first = True
        for button_id, title, action, shown in operations:
            if not shown:
                continue
            if first:
                menu.add.vertical_margin(_GAP * scale)
                first = False
            menu.add.button(
                title,
                action,
                button_id=button_id,
                selection_effect=pixel_box_selection(scale),
                margin=(0, (ARBATA_COMPACT_MARGIN + _BUTTON_GAP) * scale),
            )
        add_pixel_title(menu, T.translate("app_banking"), scale)

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        self.char = character
        width, height = client.context.resolution
        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the app can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)
        super().__init__(client=client, height=height, width=width, **kwargs)

        theme = self._setup_theme(BG_PHONE_BANKING)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        theme.title = True
        if self.pixel_perfect:
            setup_pixel_app(
                theme, BG_PHONE_BANKING, locale, self.font_type, self.scale
            )
        self._menu_config["theme"] = theme

        self.add_menu_items(self.menu)
        if self.pixel_perfect:
            finish_pixel_menu(self.menu, self.scale, APP_MARGIN)
        self.reset_theme()
