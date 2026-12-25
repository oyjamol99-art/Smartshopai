"""Centralized Uzbek button text constants for reply keyboards and filters."""

from __future__ import annotations

# Asosiy menyu tugmalari
BTN_PRODUCTS = "🛍 Mahsulotlar"
BTN_PLACE_ORDER = "🛒 Buyurtma berish"
BTN_ADMIN_ORDERS = "📦 Buyurtmalar"
BTN_SALES_REPORTS = "📊 Sotuv hisobotlari"
BTN_AI_ASSISTANT = "🤖 AI Sotuv Yordamchisi"
BTN_CREATE_AD = "📢 Reklama yaratish"
BTN_MY_ACCOUNT = "👤 Mening hisobim"
BTN_HELP_SUPPORT = "🆘 Yordam"
BTN_HELP_SUPPORT_LEGACY = "🆘 Yordam va qo‘llab-quvvatlash"

# Xaridor uchun toza va ixcham menyu (ortiqcha admin tugmalarisiz)
CUSTOMER_MENU_BUTTONS: tuple[str, ...] = (
    BTN_PRODUCTS,
    BTN_PLACE_ORDER,
    BTN_AI_ASSISTANT,
    BTN_MY_ACCOUNT,
    BTN_HELP_SUPPORT,
)

# Administrator uchun to'liq boshqaruv menyusi (2 tadan qator)
ADMIN_MENU_BUTTONS: tuple[str, ...] = (
    BTN_PRODUCTS,
    BTN_PLACE_ORDER,
    BTN_ADMIN_ORDERS,
    BTN_SALES_REPORTS,
    BTN_AI_ASSISTANT,
    BTN_CREATE_AD,
    BTN_MY_ACCOUNT,
    BTN_HELP_SUPPORT,
)

# Barcha menyu matnlari (FSM text handlerlarni himoyalash uchun)
MAIN_MENU_BUTTONS: tuple[str, ...] = (
    BTN_PRODUCTS,
    BTN_PLACE_ORDER,
    BTN_ADMIN_ORDERS,
    BTN_SALES_REPORTS,
    BTN_AI_ASSISTANT,
    BTN_CREATE_AD,
    BTN_MY_ACCOUNT,
    BTN_HELP_SUPPORT,
    BTN_HELP_SUPPORT_LEGACY,
)

# Yordamchi reply tugmalari
BTN_BACK_TO_MENU = "🏠 Asosiy menyu"
BTN_CANCEL = "❌ Bekor qilish"
BTN_SHARE_PHONE = "📱 Telefon raqamni yuborish"
