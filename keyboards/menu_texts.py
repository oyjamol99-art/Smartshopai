"""Centralized Uzbek button text constants for reply keyboards and filters."""

from __future__ import annotations

# Asosiy menyu tugmalari (7 ta bo'lim, har qatorda 2 tadan)
BTN_PRODUCTS = "🛍 Mahsulotlar"
BTN_PLACE_ORDER = "🛒 Buyurtma berish"
BTN_AI_ASSISTANT = "🤖 AI Sotuv Yordamchisi"
BTN_CREATE_AD = "📢 Reklama yaratish"
BTN_SALES_REPORTS = "📊 Sotuv hisobotlari"
BTN_MY_ACCOUNT = "👤 Mening hisobim"
BTN_HELP_SUPPORT = "🆘 Yordam va qo‘llab-quvvatlash"

MAIN_MENU_BUTTONS: tuple[str, ...] = (
    BTN_PRODUCTS,
    BTN_PLACE_ORDER,
    BTN_AI_ASSISTANT,
    BTN_CREATE_AD,
    BTN_SALES_REPORTS,
    BTN_MY_ACCOUNT,
    BTN_HELP_SUPPORT,
)

# Yordamchi reply tugmalari
BTN_BACK_TO_MENU = "🏠 Asosiy menyu"
BTN_CANCEL = "❌ Bekor qilish"
BTN_SHARE_PHONE = "📱 Telefon raqamni yuborish"
