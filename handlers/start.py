"""Start, main menu, and cancel navigation handlers."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from keyboards.inline import NavCallback
from keyboards.menu_texts import BTN_BACK_TO_MENU, BTN_CANCEL
from keyboards.reply import main_menu_kb
from services.google_sheets import GoogleSheetsService

router = Router(name="start")


def _welcome_text(first_name: str) -> str:
    safe_name = html.escape(first_name or "Foydalanuvchi")
    return (
        f"👋 Assalomu alaykum, <b>{safe_name}</b>!\n\n"
        "<b>SmartShop AI</b> — aqlli savdo va boshqaruv botiga xush kelibsiz.\n\n"
        "Quyidagi asosiy menyudan kerakli bo‘limni tanlang:\n"
        "• 🛍 <b>Mahsulotlar</b> — mavjud mahsulotlar katalogi\n"
        "• 🛒 <b>Buyurtma berish</b> — tezkor buyurtma rasmiylashtirish\n"
        "• 🤖 <b>AI Sotuv Yordamchisi</b> — aqlli sotuv maslahatchisi\n"
        "• 📢 <b>Reklama yaratish</b> — tayyor reklama matnlari\n"
        "• 📊 <b>Sotuv hisobotlari</b> — real sotuv ko‘rsatkichlari\n"
        "• 👤 <b>Mening hisobim</b> — profil va buyurtmalar tarixi\n"
        "• 🆘 <b>Yordam va qo‘llab-quvvatlash</b> — savollar va murojaatlar"
    )


@router.message(StateFilter("*"), CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
) -> None:
    """Handle /start command and display the Uzbek main menu."""
    await state.clear()
    user = message.from_user
    if user is not None:
        await sheets_service.register_user_if_needed(
            user_id=user.id,
            full_name=user.full_name,
            username=user.username or "",
        )
    await message.answer(
        _welcome_text(user.first_name if user else "Foydalanuvchi"),
        reply_markup=main_menu_kb(),
    )


@router.message(StateFilter("*"), Command("menu"))
@router.message(StateFilter("*"), F.text == BTN_BACK_TO_MENU)
async def show_main_menu(message: Message, state: FSMContext) -> None:
    """Return the user to the main menu from any state."""
    await state.clear()
    await message.answer(
        "🏠 <b>Asosiy menyu</b>\nKerakli bo‘limni tanlang:",
        reply_markup=main_menu_kb(),
    )


@router.message(StateFilter("*"), Command("cancel"))
@router.message(StateFilter("*"), F.text == BTN_CANCEL)
async def cancel_action(message: Message, state: FSMContext) -> None:
    """Cancel any active FSM flow and return to the main menu."""
    current = await state.get_state()
    await state.clear()
    text = (
        "❌ Joriy amal bekor qilindi. Asosiy menyuga qaytdingiz."
        if current
        else "🏠 Siz allaqachon asosiy menyudasiz."
    )
    await message.answer(text, reply_markup=main_menu_kb())


@router.callback_query(StateFilter("*"), NavCallback.filter(F.action == "main_menu"))
async def cb_main_menu(callback: CallbackQuery, state: FSMContext) -> None:
    """Inline button callback to return to the main menu."""
    await state.clear()
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "🏠 <b>Asosiy menyu</b>\nKerakli bo‘limni tanlang:",
            reply_markup=main_menu_kb(),
        )
