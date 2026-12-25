"""Keyboard package exports."""

from keyboards.menu_texts import (
    ADMIN_MENU_BUTTONS,
    BTN_ADMIN_ORDERS,
    BTN_AI_ASSISTANT,
    BTN_BACK_TO_MENU,
    BTN_CANCEL,
    BTN_CREATE_AD,
    BTN_HELP_SUPPORT,
    BTN_HELP_SUPPORT_LEGACY,
    BTN_MY_ACCOUNT,
    BTN_PLACE_ORDER,
    BTN_PRODUCTS,
    BTN_SALES_REPORTS,
    BTN_SHARE_PHONE,
    CUSTOMER_MENU_BUTTONS,
    MAIN_MENU_BUTTONS,
)
from keyboards.reply import cancel_kb, full_name_kb, main_menu_kb, phone_request_kb

__all__ = [
    "ADMIN_MENU_BUTTONS",
    "BTN_ADMIN_ORDERS",
    "BTN_AI_ASSISTANT",
    "BTN_BACK_TO_MENU",
    "BTN_CANCEL",
    "BTN_CREATE_AD",
    "BTN_HELP_SUPPORT",
    "BTN_HELP_SUPPORT_LEGACY",
    "BTN_MY_ACCOUNT",
    "BTN_PLACE_ORDER",
    "BTN_PRODUCTS",
    "BTN_SALES_REPORTS",
    "BTN_SHARE_PHONE",
    "CUSTOMER_MENU_BUTTONS",
    "MAIN_MENU_BUTTONS",
    "cancel_kb",
    "full_name_kb",
    "main_menu_kb",
    "phone_request_kb",
]
