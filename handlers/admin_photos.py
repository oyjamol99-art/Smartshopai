"""Admin-only handler for uploading product photos and saving Telegram file_id to Google Sheets."""

from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from keyboards.inline import AdminPhotoCallback
from keyboards.menu_texts import MAIN_MENU_BUTTONS
from keyboards.reply import cancel_kb, main_menu_kb
from services.google_sheets import GoogleSheetsError, GoogleSheetsService
from states.forms import AdminPhotoStates

logger = logging.getLogger(__name__)
router = Router(name="admin_photos")


def _is_admin(user_id: int | None, settings: Settings) -> bool:
    return bool(user_id and user_id in settings.admin_ids)


async def _start_upload_prompt(
    sheets_service: GoogleSheetsService,
) -> str:
    """Build step 1 prompt with a quick preview of existing product IDs."""
    preview_block = ""
    try:
        products = await sheets_service.get_all_products()
        if products:
            lines = []
            for p in products[:15]:
                status_icon = "🖼" if p.resolved_image else "▫️"
                lines.append(
                    f"{status_icon} <code>{html.escape(p.id)}</code> — {html.escape(p.name)}"
                )
            preview_block = "\n\n<b>Mavjud mahsulotlar:</b>\n" + "\n".join(lines)
    except GoogleSheetsError:
        preview_block = ""

    return (
        "🖼 <b>Mahsulot rasmini yuklash (1/2)</b>\n\n"
        "Rasm biriktirmoqchi bo‘lgan mahsulotning <b>ID raqamini</b> yuboring "
        "(masalan: <code>1</code>):"
        f"{preview_block}"
    )


@router.message(StateFilter("*"), Command("upload_photo", "rasm_yuklash"))
async def cmd_upload_photo(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Start admin product photo upload via /upload_photo or /rasm_yuklash."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await message.answer("🔒 Bu funksiya faqat administratorlar uchun.")
        return

    await state.clear()
    await state.set_state(AdminPhotoStates.entering_product_id)
    prompt = await _start_upload_prompt(sheets_service)
    await message.answer(prompt, reply_markup=cancel_kb())


@router.callback_query(StateFilter("*"), AdminPhotoCallback.filter(F.action == "start"))
async def cb_start_upload_photo(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Start admin product photo upload from the My Account admin button."""
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("🔒 Faqat administratorlar uchun!", show_alert=True)
        return

    await state.clear()
    await state.set_state(AdminPhotoStates.entering_product_id)
    await callback.answer()
    if callback.message:
        prompt = await _start_upload_prompt(sheets_service)
        await callback.message.answer(prompt, reply_markup=cancel_kb())


@router.message(
    AdminPhotoStates.entering_product_id,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_product_id_for_photo(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Step 1/2: Verify product ID exists in Google Sheets and request the photo."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    product_id = (message.text or "").strip()
    if not product_id:
        await message.answer("⚠️ Iltimos, mahsulot ID raqamini kiriting.", reply_markup=cancel_kb())
        return

    try:
        product = await sheets_service.get_any_product_by_id(product_id)
    except GoogleSheetsError as exc:
        await state.clear()
        await message.answer(
            f"⚠️ Google Sheets bilan bog‘lanishda xatolik: {html.escape(str(exc))}",
            reply_markup=main_menu_kb(is_admin=True),
        )
        return

    if product is None:
        await message.answer(
            f"⚠️ <code>{html.escape(product_id)}</code> ID raqamli mahsulot "
            "Google Sheets <code>Products</code> jadvalida topilmadi.\n"
            "Iltimos, to‘g‘ri ID raqamini qayta yuboring yoki bekor qiling:",
            reply_markup=cancel_kb(),
        )
        return

    await state.update_data(product_id=product.id, product_name=product.name)
    await state.set_state(AdminPhotoStates.uploading_photo)
    await message.answer(
        "🖼 <b>Mahsulot rasmini yuklash (2/2)</b>\n\n"
        f"🛍 <b>Tanlangan mahsulot:</b> {html.escape(product.name)} "
        f"(ID: <code>{html.escape(product.id)}</code>)\n\n"
        "Endi shu mahsulotning <b>rasmini</b> yuboring:",
        reply_markup=cancel_kb(),
    )


@router.message(AdminPhotoStates.uploading_photo, F.photo)
async def receive_product_photo(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Step 2/2: Extract Telegram file_id and save it to Products.image_file_id."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    assert message.photo
    file_id = message.photo[-1].file_id
    data = await state.get_data()
    product_id = str(data.get("product_id", "")).strip()
    product_name = str(data.get("product_name", product_id)).strip()

    if not product_id:
        await state.clear()
        await message.answer(
            "⚠️ Mahsulot ID topilmadi. Iltimos, /upload_photo ni qaytadan boshlang.",
            reply_markup=main_menu_kb(is_admin=True),
        )
        return

    try:
        await sheets_service.update_product_image_file_id(product_id, file_id)
    except GoogleSheetsError as exc:
        logger.warning("Mahsulot image_file_id saqlashda xatolik (%s): %s", product_id, exc)
        await state.clear()
        await message.answer(
            "⚠️ Rasmni Google Sheets’ga yozishda xatolik yuz berdi:\n"
            f"<code>{html.escape(str(exc))}</code>\n\n"
            "<i>Agar Apps Script Web App ishlatayotgan bo‘lsangiz, yangilangan "
            "Code.gs ni «New version» qilib qayta deploy qilganingizni tekshiring.</i>",
            reply_markup=main_menu_kb(is_admin=True),
        )
        return

    await state.clear()
    await message.answer_photo(
        photo=file_id,
        caption=(
            "✅ <b>Mahsulot rasmi muvaffaqiyatli yuklandi!</b>\n\n"
            f"🛍 <b>Mahsulot:</b> {html.escape(product_name)}\n"
            f"🆔 <b>ID:</b> <code>{html.escape(product_id)}</code>\n"
            f"💾 <b>Saqlangan ustun:</b> <code>Products → image_file_id</code>\n\n"
            "Endi xaridorlar katalogda ushbu mahsulotni rasm bilan ko‘rishadi."
        ),
        reply_markup=main_menu_kb(is_admin=True),
    )


@router.message(
    AdminPhotoStates.uploading_photo,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def expect_photo_not_text(message: Message) -> None:
    """Prompt admin to send an actual photo instead of text."""
    await message.answer(
        "⚠️ Iltimos, matn emas, mahsulotning <b>rasmini</b> (Photo) yuboring "
        "yoki <b>«❌ Bekor qilish»</b> tugmasini bosing.",
        reply_markup=cancel_kb(),
    )
