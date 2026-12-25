"""Reply keyboards for SmartShop AI (clean role-aware Uzbek interface, 2 buttons per row)."""

from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import ReplyKeyboardBuilder

from keyboards.menu_texts import (
    ADMIN_MENU_BUTTONS,
    BTN_BACK_TO_MENU,
    BTN_CANCEL,
    BTN_SHARE_PHONE,
    CUSTOMER_MENU_BUTTONS,
)


def main_menu_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Build a clean, role-aware main menu reply keyboard (2 buttons per row)."""
    buttons = ADMIN_MENU_BUTTONS if is_admin else CUSTOMER_MENU_BUTTONS
    builder = ReplyKeyboardBuilder()
    for text in buttons:
        builder.button(text=text)
    builder.adjust(2)
    return builder.as_markup(
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Kerakli bo‘limni tanlang...",
    )


def cancel_kb() -> ReplyKeyboardMarkup:
    """Build a clean cancel reply keyboard for active FSM steps."""
    builder = ReplyKeyboardBuilder()
    builder.button(text=BTN_CANCEL)
    builder.button(text=BTN_BACK_TO_MENU)
    builder.adjust(2)
    return builder.as_markup(
        resize_keyboard=True,
        one_time_keyboard=False,
        input_field_placeholder="Ma’lumot kiriting yoki bekor qiling...",
    )


def full_name_kb(suggested_name: str | None = None) -> ReplyKeyboardMarkup:
    """Build a reply keyboard with an optional 1-tap suggested full name."""
    rows: list[list[KeyboardButton]] = []
    cleaned = (suggested_name or "").strip()
    if cleaned:
        rows.append([KeyboardButton(text=cleaned[:64])])
    rows.append([KeyboardButton(text=BTN_CANCEL), KeyboardButton(text=BTN_BACK_TO_MENU)])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder="Ism-familiyangizni kiriting...",
    )


def phone_request_kb() -> ReplyKeyboardMarkup:
    """Build a reply keyboard allowing one-tap contact sharing or cancellation."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SHARE_PHONE, request_contact=True)],
            [KeyboardButton(text=BTN_CANCEL), KeyboardButton(text=BTN_BACK_TO_MENU)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder="Telefon raqamingizni yuboring...",
    )
