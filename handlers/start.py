"""Start, main menu, and cancel navigation handlers (role-aware)."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from keyboards.inline import NavCallback
from keyboards.menu_texts import BTN_BACK_TO_MENU, BTN_CANCEL
from keyboards.reply import main_menu_kb
from services.google_sheets import GoogleSheetsService

router = Router(name="start")


def _welcome_text(first_name: str, is_admin: bool) -> str:
    safe_name = html.escape(first_name or "Foydalanuvchi")
    if is_admin:
        return (
            f"👋 Assalomu alaykum, <b>{safe_name}</b>!\n\n"
            "<b>SmartShop AI</b> — administrator boshqaruv paneli faol.\n"
            "Quyidagi menyudan kerakli bo‘limni tanlang:"
        )
    return (
        f"👋 Assalomu alaykum, <b>{safe_name}</b>!\n\n"
        "<b>SmartShop AI</b> do‘koniga xush kelibsiz.\n"
        "Mavjud (READY) va Xitoydan oldindan buyurtma (PREORDER) mahsulotlarni "
        "ko‘rish uchun pastdagi menyudan foydalaning:"
    )


@router.message(StateFilter("*"), CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Handle /start command and display the role-appropriate Uzbek main menu."""
    await state.clear()
    user = message.from_user
    is_admin = bool(user and user.id in settings.admin_ids)
    if user is not None:
        await sheets_service.register_user_if_needed(
            user_id=user.id,
            full_name=user.full_name,
            username=user.username or "",
        )
    await message.answer(
        _welcome_text(user.first_name if user else "Foydalanuvchi", is_admin=is_admin),
        reply_markup=main_menu_kb(is_admin=is_admin),
    )


@router.message(StateFilter("*"), Command("menu"))
@router.message(StateFilter("*"), F.text == BTN_BACK_TO_MENU)
async def show_main_menu(message: Message, state: FSMContext, settings: Settings) -> None:
    """Return the user to the main menu from any state."""
    await state.clear()
    is_admin = bool(message.from_user and message.from_user.id in settings.admin_ids)
    await message.answer(
        "🏠 <b>Asosiy menyu</b>\nKerakli bo‘limni tanlang:",
        reply_markup=main_menu_kb(is_admin=is_admin),
    )


@router.message(StateFilter("*"), Command("cancel"))
@router.message(StateFilter("*"), F.text == BTN_CANCEL)
async def cancel_action(message: Message, state: FSMContext, settings: Settings) -> None:
    """Cancel any active FSM flow and return to the main menu."""
    current = await state.get_state()
    await state.clear()
    is_admin = bool(message.from_user and message.from_user.id in settings.admin_ids)
    text = (
        "❌ Joriy amal bekor qilindi. Asosiy menyuga qaytdingiz."
        if current
        else "🏠 Siz allaqachon asosiy menyudasiz."
    )
    await message.answer(text, reply_markup=main_menu_kb(is_admin=is_admin))


@router.callback_query(StateFilter("*"), NavCallback.filter(F.action == "main_menu"))
async def cb_main_menu(callback: CallbackQuery, state: FSMContext, settings: Settings) -> None:
    """Inline button callback to return to the main menu."""
    await state.clear()
    await callback.answer()
    is_admin = callback.from_user.id in settings.admin_ids
    if callback.message:
        await callback.message.answer(
            "🏠 <b>Asosiy menyu</b>\nKerakli bo‘limni tanlang:",
            reply_markup=main_menu_kb(is_admin=is_admin),
        )
