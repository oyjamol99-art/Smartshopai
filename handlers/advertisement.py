"""Create Advertisement handlers with guided multi-step FSM flow."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from keyboards.inline import AdCallback, ad_platform_kb, ad_result_kb, ad_tone_kb
from keyboards.menu_texts import BTN_CREATE_AD, MAIN_MENU_BUTTONS
from keyboards.reply import cancel_kb, main_menu_kb
from services.ai_service import PLATFORM_LABELS, AIService
from states.forms import AdvertisementStates

router = Router(name="advertisement")


@router.message(StateFilter("*"), F.text == BTN_CREATE_AD)
async def open_create_ad(message: Message, state: FSMContext, settings: Settings) -> None:
    """Start the advertisement creation wizard (admin only)."""
    await state.clear()
    user_id = message.from_user.id if message.from_user else 0
    if user_id not in settings.admin_ids:
        await message.answer("🔒 Reklama yaratish bo‘limi faqat administratorlar uchun.")
        return
    await state.set_state(AdvertisementStates.choosing_platform)
    await message.answer(
        "📢 <b>Reklama yaratish</b>\n\n"
        "Reklama matnini qaysi platforma uchun tayyorlamoqchisiz? Tanlang:",
        reply_markup=ad_platform_kb(),
    )


@router.callback_query(StateFilter("*"), AdCallback.filter(F.action == "restart"))
async def cb_restart_ad(callback: CallbackQuery, state: FSMContext) -> None:
    """Restart the advertisement wizard."""
    await state.clear()
    await state.set_state(AdvertisementStates.choosing_platform)
    if callback.message:
        await callback.message.edit_text(
            "📢 <b>Reklama yaratish</b>\n\n"
            "Reklama matnini qaysi platforma uchun tayyorlamoqchisiz? Tanlang:",
            reply_markup=ad_platform_kb(),
        )
    await callback.answer()


@router.callback_query(AdCallback.filter(F.action == "platform"))
async def cb_select_platform(
    callback: CallbackQuery,
    callback_data: AdCallback,
    state: FSMContext,
) -> None:
    """Save chosen platform and ask for the real product or service name."""
    platform = callback_data.value or "telegram"
    await state.update_data(platform=platform)
    await state.set_state(AdvertisementStates.entering_product_name)
    await callback.answer()

    label = PLATFORM_LABELS.get(platform, platform)
    if callback.message:
        await callback.message.answer(
            f"📢 <b>Tanlangan format:</b> {html.escape(label)}\n\n"
            "1️⃣ Reklama qilinadigan mahsulot yoki xizmat nomini yozing:",
            reply_markup=cancel_kb(),
        )


@router.message(
    AdvertisementStates.entering_product_name,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_ad_product_name(message: Message, state: FSMContext) -> None:
    """Store product name and request key offer details."""
    product_name = (message.text or "").strip()
    if len(product_name) < 2:
        await message.answer("⚠️ Iltimos, mahsulot yoki xizmat nomini to‘liqroq yozing.")
        return

    await state.update_data(product_name=product_name)
    await state.set_state(AdvertisementStates.entering_offer_details)
    await message.answer(
        "2️⃣ Asosiy afzalliklar, narx, yetkazib berish yoki maxsus taklif tafsilotlarini yozing:",
        reply_markup=cancel_kb(),
    )


@router.message(
    AdvertisementStates.entering_offer_details,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_ad_offer_details(message: Message, state: FSMContext) -> None:
    """Store offer details and prompt for tone selection."""
    offer_details = (message.text or "").strip()
    if len(offer_details) < 5:
        await message.answer("⚠️ Iltimos, taklif tafsilotlarini biroz batafsilroq kiriting.")
        return

    await state.update_data(offer_details=offer_details)
    await state.set_state(AdvertisementStates.choosing_tone)
    await message.answer(
        "3️⃣ Reklama uslubini tanlang:",
        reply_markup=ad_tone_kb(),
    )


@router.callback_query(AdCallback.filter(F.action == "tone"))
async def cb_generate_ad(
    callback: CallbackQuery,
    callback_data: AdCallback,
    state: FSMContext,
    settings: Settings,
    ai_service: AIService,
) -> None:
    """Generate the final Uzbek advertisement copy."""
    data = await state.get_data()
    product_name = str(data.get("product_name", "")).strip()
    offer_details = str(data.get("offer_details", "")).strip()
    platform = str(data.get("platform", "telegram"))
    tone = callback_data.value or "professional"

    if not product_name or not offer_details:
        await callback.answer("Ma’lumotlar to‘liq emas. Qaytadan boshlang.", show_alert=True)
        await state.clear()
        return

    await callback.answer("Reklama tayyorlanmoqda...")
    if callback.message:
        await callback.message.edit_text("⏳ Reklama matni tayyorlanmoqda...")

    ad_text = await ai_service.generate_advertisement(
        platform=platform,
        product_name=product_name,
        offer_details=offer_details,
        tone=tone,
    )

    await state.clear()
    if callback.message:
        header = "📢 <b>Tayyor reklama matni:</b>\n\n"
        try:
            await callback.message.edit_text(
                header + ad_text,
                reply_markup=ad_result_kb(),
            )
        except TelegramBadRequest:
            await callback.message.edit_text(
                header + html.escape(ad_text),
                reply_markup=ad_result_kb(),
            )
        await callback.message.answer(
            "✅ Matndan nusxa olib joylashtirishingiz mumkin.",
            reply_markup=main_menu_kb(is_admin=callback.from_user.id in settings.admin_ids),
        )
