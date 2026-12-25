"""Help and Support handlers: FAQ topics and support ticket submission."""

from __future__ import annotations

import html

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from keyboards.inline import SupportCallback, support_back_kb, support_kb
from keyboards.menu_texts import (
    BTN_HELP_SUPPORT,
    BTN_HELP_SUPPORT_LEGACY,
    MAIN_MENU_BUTTONS,
)
from keyboards.reply import cancel_kb, main_menu_kb
from services.google_sheets import GoogleSheetsError, GoogleSheetsService
from states.forms import SupportStates

router = Router(name="support")

FAQ_TOPICS: dict[str, str] = {
    "order": (
        "❓ <b>Buyurtma qanday beriladi?</b>\n\n"
        "1. Asosiy menyudan <b>«🛒 Buyurtma berish»</b> yoki <b>«🛍 Mahsulotlar»</b> bo‘limini oching.\n"
        "2. Kerakli mahsulotni va miqdorini tanlang.\n"
        "3. Telefon raqamingiz va manzil/izohingizni kiriting.\n"
        "4. Buyurtmani tasdiqlang — u avtomatik ravishda Google Sheets jadvaliga yoziladi."
    ),
    "sheets": (
        "📄 <b>Google Sheets qanday ulanadi?</b>\n\n"
        "1. Google Cloud Console orqali Service Account yarating va JSON kalitini yuklab oling.\n"
        "2. Google Sheets jadvalingizni ushbu Service Account email manziliga <i>Editor</i> huquqi bilan ulashing.\n"
        "3. <code>.env</code> faylida <code>GOOGLE_SHEETS_ID</code> va "
        "<code>GOOGLE_CREDENTIALS_FILE</code> qiymatlarini kiriting.\n"
        "4. Bot qayta ishga tushganda <code>Products</code>, <code>Orders</code>, <code>Users</code> va "
        "<code>SupportTickets</code> varaqlari avtomatik tayyorlanadi."
    ),
    "ai": (
        "🤖 <b>AI Sotuv Yordamchisi qanday ishlaydi?</b>\n\n"
        "AI Sotuv Yordamchisi sotuv skriptlari, mijoz e’tirozlariga javoblar va katalogdagi "
        "real mahsulotlar bo‘yicha tavsiyalar tayyorlaydi.\n"
        "To‘liq generativ AI funksiyasi uchun <code>.env</code> faylida "
        "<code>GEMINI_API_KEY</code> ni kiritishingiz kifoya."
    ),
}


def _support_overview(settings: Settings) -> str:
    contact_lines: list[str] = []
    if settings.support_username:
        contact_lines.append(f"💬 Telegram: @{html.escape(settings.support_username)}")
    if settings.support_phone:
        contact_lines.append(f"📞 Telefon: <code>{html.escape(settings.support_phone)}</code>")
    contacts_block = (
        "\n\n<b>Aloqa ma’lumotlari:</b>\n" + "\n".join(contact_lines)
        if contact_lines
        else ""
    )
    return (
        "🆘 <b>Yordam va qo‘llab-quvvatlash</b>\n\n"
        "Quyidagi ko‘p beriladigan savollardan birini tanlang yoki "
        "to‘g‘ridan-to‘g‘ri murojaat qoldiring:"
        f"{contacts_block}"
    )


@router.message(StateFilter("*"), F.text.in_({BTN_HELP_SUPPORT, BTN_HELP_SUPPORT_LEGACY}))
async def open_support(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Open Help and Support menu."""
    await state.clear()
    await message.answer(
        _support_overview(settings),
        reply_markup=support_kb(settings.support_username),
    )


@router.callback_query(SupportCallback.filter(F.action == "back"))
async def cb_support_back(callback: CallbackQuery, settings: Settings) -> None:
    """Return to Help and Support overview."""
    if callback.message:
        try:
            await callback.message.edit_text(
                _support_overview(settings),
                reply_markup=support_kb(settings.support_username),
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer()


@router.callback_query(SupportCallback.filter(F.action == "faq"))
async def cb_support_faq(callback: CallbackQuery, callback_data: SupportCallback) -> None:
    """Display selected FAQ answer."""
    body = FAQ_TOPICS.get(callback_data.topic, "Ma’lumot topilmadi.")
    if callback.message:
        try:
            await callback.message.edit_text(body, reply_markup=support_back_kb())
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer()


@router.callback_query(SupportCallback.filter(F.action == "ticket"))
async def cb_start_ticket(callback: CallbackQuery, state: FSMContext) -> None:
    """Start support ticket submission FSM."""
    await state.set_state(SupportStates.entering_message)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "✉️ <b>Murojaat qoldirish</b>\n\n"
            "Savolingiz yoki muammoyingizni batafsil yozib yuboring. "
            "Mutaxassislarimiz siz bilan bog‘lanadi:",
            reply_markup=cancel_kb(),
        )


@router.message(SupportStates.entering_message, F.text, ~F.text.in_(MAIN_MENU_BUTTONS))
async def receive_support_ticket(
    message: Message,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    settings: Settings,
    bot: Bot,
) -> None:
    """Save support ticket to Google Sheets (if configured) and notify admins."""
    text = (message.text or "").strip()
    if len(text) < 5:
        await message.answer("⚠️ Iltimos, murojaatingizni kamida 5 ta belgi bilan yozing.")
        return

    user = message.from_user
    user_id = user.id if user else 0
    full_name = user.full_name if user else "Noma’lum"

    try:
        ticket_id = await sheets_service.create_support_ticket(
            user_id=user_id,
            full_name=full_name,
            message_text=text,
        )
    except GoogleSheetsError:
        ticket_id = "YUBORILDI"

    await state.clear()
    await message.answer(
        "✅ <b>Murojaatingiz qabul qilindi!</b>\n\n"
        f"🆔 Murojaat raqami: <code>{html.escape(ticket_id)}</code>\n"
        "Qo‘llab-quvvatlash jamoamiz tez orada javob beradi.",
        reply_markup=main_menu_kb(is_admin=user_id in settings.admin_ids),
    )

    if settings.admin_ids:
        admin_notice = (
            "🆘 <b>Yangi qo‘llab-quvvatlash murojaati</b>\n\n"
            f"🆔 <code>{html.escape(ticket_id)}</code>\n"
            f"👤 Foydalanuvchi: {html.escape(full_name)} (<code>{user_id}</code>)\n"
            f"💬 Xabar:\n{html.escape(text)}"
        )
        for admin_id in settings.admin_ids:
            try:
                await bot.send_message(admin_id, admin_notice)
            except Exception:
                pass
