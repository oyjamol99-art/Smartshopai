"""AI Sales Assistant handlers (Uzbek interactive mode)."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from keyboards.inline import AICallback, ai_assistant_kb
from keyboards.menu_texts import BTN_AI_ASSISTANT, MAIN_MENU_BUTTONS
from keyboards.reply import main_menu_kb
from services.ai_service import MODE_TITLES, AIService
from services.google_sheets import GoogleSheetsError, GoogleSheetsService
from states.forms import AIAssistantStates

router = Router(name="ai_assistant")


def _intro_text(mode: str, ai_ready: bool) -> str:
    mode_title = MODE_TITLES.get(mode, "Erkin sotuv maslahati")
    status_line = (
        "🟢 AI dvigateli faol (Gemini API ulangan)."
        if ai_ready
        else "🟡 AI API kaliti hali kiritilmagan (tuzilmaviy rejim faol)."
    )
    return (
        "🤖 <b>AI Sotuv Yordamchisi</b>\n\n"
        f"{status_line}\n"
        f"📌 <b>Faol rejim:</b> {html.escape(mode_title)}\n\n"
        "Savolingizni yoki mijoz vaziyatini yozib yuboring.\n"
        "Quyidagi tugmalar orqali yordamchi rejimini o‘zgartirishingiz mumkin:"
    )


@router.message(StateFilter("*"), F.text == BTN_AI_ASSISTANT)
async def open_ai_assistant(
    message: Message,
    state: FSMContext,
    ai_service: AIService,
) -> None:
    """Activate AI Sales Assistant mode."""
    await state.clear()
    await state.set_state(AIAssistantStates.chatting)
    await state.update_data(mode="general")
    await message.answer(
        _intro_text("general", ai_service.is_configured),
        reply_markup=ai_assistant_kb(active_mode="general"),
    )


@router.callback_query(AICallback.filter(F.action == "mode"))
async def cb_switch_ai_mode(
    callback: CallbackQuery,
    callback_data: AICallback,
    state: FSMContext,
    ai_service: AIService,
) -> None:
    """Switch the active sales assistant consultation mode."""
    mode = callback_data.mode or "general"
    await state.set_state(AIAssistantStates.chatting)
    await state.update_data(mode=mode)
    if callback.message:
        try:
            await callback.message.edit_text(
                _intro_text(mode, ai_service.is_configured),
                reply_markup=ai_assistant_kb(active_mode=mode),
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer(f"Rejim: {MODE_TITLES.get(mode, mode)}")


@router.callback_query(AICallback.filter(F.action == "reset"))
async def cb_reset_ai(
    callback: CallbackQuery,
    state: FSMContext,
    ai_service: AIService,
) -> None:
    """Reset the assistant session back to default mode."""
    await state.set_state(AIAssistantStates.chatting)
    await state.update_data(mode="general")
    if callback.message:
        try:
            await callback.message.edit_text(
                "🔄 Suhbat yangilandi.\n\n" + _intro_text("general", ai_service.is_configured),
                reply_markup=ai_assistant_kb(active_mode="general"),
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer("Suhbat tozalandi")


@router.callback_query(StateFilter("*"), AICallback.filter(F.action == "stop"))
async def cb_stop_ai(callback: CallbackQuery, state: FSMContext, settings: Settings) -> None:
    """Exit AI Sales Assistant mode."""
    await state.clear()
    await callback.answer("Suhbat yakunlandi")
    if callback.message:
        await callback.message.answer(
            "🏠 AI Sotuv Yordamchisi yopildi. Asosiy menyudan bo‘lim tanlang:",
            reply_markup=main_menu_kb(is_admin=callback.from_user.id in settings.admin_ids),
        )


@router.message(AIAssistantStates.chatting, F.text, ~F.text.in_(MAIN_MENU_BUTTONS))
async def handle_ai_query(
    message: Message,
    state: FSMContext,
    ai_service: AIService,
    sheets_service: GoogleSheetsService,
) -> None:
    """Process a user prompt in AI Sales Assistant mode."""
    query = (message.text or "").strip()
    if not query:
        return

    data = await state.get_data()
    mode = str(data.get("mode", "general"))

    waiting = await message.answer("⏳ Javob tayyorlanmoqda...")

    products = []
    if sheets_service.is_configured:
        try:
            products = await sheets_service.get_active_products()
        except GoogleSheetsError:
            products = []

    answer_text = await ai_service.answer_sales_query(
        query=query,
        mode=mode,
        products=products,
    )

    try:
        await waiting.edit_text(
            answer_text,
            reply_markup=ai_assistant_kb(active_mode=mode),
        )
    except TelegramBadRequest:
        await waiting.edit_text(
            html.escape(answer_text),
            reply_markup=ai_assistant_kb(active_mode=mode),
        )
