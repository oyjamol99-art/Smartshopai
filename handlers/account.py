"""My Account handlers: Telegram profile, personal orders, admin access, and integration status."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, User

from config import Settings
from keyboards.inline import AccountCallback, account_kb
from keyboards.menu_texts import BTN_MY_ACCOUNT
from services.ai_service import AIService
from services.google_sheets import (
    GoogleSheetsError,
    GoogleSheetsService,
    SheetsNotConfiguredError,
)
from services.models import format_order_status, format_order_type, format_payment_status

router = Router(name="account")


async def _render_profile(
    user: User,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> str:
    role = "Administrator" if user.id in settings.admin_ids else "Mijoz"
    username = f"@{user.username}" if user.username else "Kiritilmagan"

    orders_line = "Google Sheets ulanmagan"
    if sheets_service.is_configured:
        try:
            user_orders = await sheets_service.get_user_orders(user.id)
            orders_line = f"{len(user_orders)} ta buyurtma"
        except GoogleSheetsError:
            orders_line = "Ma’lumotni yuklab bo‘lmadi"

    return (
        "👤 <b>Mening hisobim</b>\n\n"
        f"📛 <b>Ism:</b> {html.escape(user.full_name)}\n"
        f"🔖 <b>Username:</b> {html.escape(username)}\n"
        f"🆔 <b>Telegram ID:</b> <code>{user.id}</code>\n"
        f"🛡 <b>Rol:</b> {role}\n"
        f"📦 <b>Buyurtmalarim:</b> {html.escape(orders_line)}"
    )


@router.message(StateFilter("*"), F.text == BTN_MY_ACCOUNT)
async def open_account(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Display the user's account profile."""
    await state.clear()
    if message.from_user is None:
        return
    is_admin = message.from_user.id in settings.admin_ids
    text = await _render_profile(message.from_user, settings, sheets_service)
    await message.answer(text, reply_markup=account_kb(is_admin=is_admin))


@router.callback_query(AccountCallback.filter(F.action == "refresh"))
async def cb_refresh_account(
    callback: CallbackQuery,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Refresh user account information."""
    is_admin = callback.from_user.id in settings.admin_ids
    text = await _render_profile(callback.from_user, settings, sheets_service)
    if callback.message:
        try:
            await callback.message.edit_text(text, reply_markup=account_kb(is_admin=is_admin))
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer("Yangilandi")


@router.callback_query(AccountCallback.filter(F.action == "orders"))
async def cb_account_orders(
    callback: CallbackQuery,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Show the user's real order history from Google Sheets."""
    is_admin = callback.from_user.id in settings.admin_ids
    try:
        orders = await sheets_service.get_user_orders(callback.from_user.id)
    except SheetsNotConfiguredError:
        text = (
            "📦 <b>Mening buyurtmalarim</b>\n\n"
            "⚠️ Buyurtmalar tarixini ko‘rish uchun Google Sheets integratsiyasi sozlangan bo‘lishi kerak."
        )
    except GoogleSheetsError as exc:
        text = f"📦 <b>Mening buyurtmalarim</b>\n\n⚠️ {html.escape(str(exc))}"
    else:
        if not orders:
            text = (
                "📦 <b>Mening buyurtmalarim</b>\n\n"
                "Sizda hali rasmiylashtirilgan buyurtmalar mavjud emas."
            )
        else:
            lines = ["📦 <b>Oxirgi buyurtmalaringiz:</b>", ""]
            for order in orders[:10]:
                lines.append(
                    f"• <code>{html.escape(order.order_id)}</code> — "
                    f"{html.escape(order.product_name)} ({order.quantity} dona)\n"
                    f"  🏷 {html.escape(format_order_type(order.order_type))}\n"
                    f"  💰 {html.escape(order.formatted_total)} | "
                    f"{html.escape(format_order_status(order.status, order.order_type))}\n"
                    f"  💼 {html.escape(format_payment_status(order.payment_status))} | "
                    f"🕒 {html.escape(order.created_at)}"
                )
            text = "\n".join(lines)

    if callback.message:
        try:
            await callback.message.edit_text(text, reply_markup=account_kb(is_admin=is_admin))
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer()


@router.callback_query(AccountCallback.filter(F.action == "status"))
async def cb_integration_status(
    callback: CallbackQuery,
    settings: Settings,
    sheets_service: GoogleSheetsService,
    ai_service: AIService,
) -> None:
    """Check and show live integration status for Google Sheets and AI API."""
    is_admin = callback.from_user.id in settings.admin_ids
    sheets_ok, sheets_msg = await sheets_service.health_check()
    sheets_icon = "🟢" if sheets_ok else "🟡"
    ai_icon = "🟢" if ai_service.is_configured else "🟡"
    ai_msg = "Ulangan (Gemini API)" if ai_service.is_configured else "Sozlanmagan (GEMINI_API_KEY)"

    text = (
        "🔗 <b>Tizim integratsiya holati</b>\n\n"
        f"{sheets_icon} <b>Google Sheets:</b> {html.escape(sheets_msg)}\n"
        f"{ai_icon} <b>AI Sotuv Yordamchisi:</b> {html.escape(ai_msg)}"
    )
    if callback.message:
        try:
            await callback.message.edit_text(text, reply_markup=account_kb(is_admin=is_admin))
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer("Holat tekshirildi")
