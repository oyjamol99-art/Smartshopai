"""Admin-only handler for adding new products (with optional Telegram photo) to Google Sheets."""

from __future__ import annotations

import html
import logging
import math
import re

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from keyboards.inline import (
    AdminProductCallback,
    admin_product_sale_type_kb,
    admin_product_skip_photo_kb,
)
from keyboards.menu_texts import MAIN_MENU_BUTTONS
from keyboards.reply import cancel_kb, main_menu_kb
from services.google_sheets import GoogleSheetsError, GoogleSheetsService
from services.models import Product, format_sale_type, normalize_sale_type
from states.forms import AdminProductStates

logger = logging.getLogger(__name__)
router = Router(name="admin_products")

_SKIP_TOKENS = {"-", "—", "yoq", "yo'q", "yo‘q", "skip"}
_CURRENCY_SUFFIX_RE = re.compile(r"\s*(?:so['‘’`]?m|sum|som|uzs)\s*$", re.IGNORECASE)
_THOUSANDS_GROUP_RE = re.compile(r"^\d{1,3}(?:[.,]\d{3})+$")


def _is_admin(user_id: int | None, settings: Settings) -> bool:
    return bool(user_id and user_id in settings.admin_ids)


def _parse_price(raw: str) -> float | None:
    cleaned = _CURRENCY_SUFFIX_RE.sub("", (raw or "").strip())
    cleaned = cleaned.replace(" ", "").replace("\u00a0", "").replace("_", "")
    if not cleaned:
        return None
    if _THOUSANDS_GROUP_RE.match(cleaned):
        cleaned = cleaned.replace(",", "").replace(".", "")
    else:
        cleaned = cleaned.replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return round(value, 2)


def _format_created_product_summary(product: Product) -> str:
    lines = [
        "✅ <b>Yangi mahsulot Google Sheets’ga qo‘shildi!</b>",
        "",
        f"🆔 <b>ID:</b> <code>{html.escape(product.id)}</code>",
        f"🏷 <b>Turi:</b> {html.escape(format_sale_type(product.sale_type))}",
        f"🛍 <b>Nomi:</b> {html.escape(product.name)}",
        f"📂 <b>Kategoriya:</b> {html.escape(product.category)}",
        f"💵 <b>Narxi:</b> <b>{html.escape(product.formatted_price)}</b>",
    ]
    if product.is_preorder:
        eta_text = html.escape(product.eta_days) if product.eta_days else "Ko‘rsatilmagan"
        lines.append(f"⏳ <b>Yetib kelish muddati:</b> {eta_text}")
    else:
        lines.append(f"📦 <b>Omborda:</b> {product.stock} dona")

    if product.description:
        lines.append(f"📝 <b>Tavsif:</b> {html.escape(product.description)}")

    photo_status = "🖼 Yuklandi (Telegram file_id)" if product.image_file_id else "▫️ Rasmsiz"
    lines.append(f"📷 <b>Rasm:</b> {photo_status}")
    lines.append("")
    lines.append("Endi mahsulot katalogda xaridorlarga ko‘rinadi.")
    return "\n".join(lines)


def _start_prompt_text() -> str:
    return (
        "➕ <b>Yangi mahsulot qo‘shish (1/7)</b>\n\n"
        "Avval mahsulot sotuv turini tanlang:\n"
        "• <b>✅ Mavjud (READY)</b> — qo‘lingizda bor, darhol sotiladi\n"
        "• <b>🇨🇳 Oldindan buyurtma (PREORDER)</b> — Xitoydan buyurtma qilinadi\n\n"
        "<i>Bekor qilish uchun /cancel yozishingiz mumkin.</i>"
    )


@router.message(StateFilter("*"), Command("add_product", "mahsulot_qoshish"))
async def cmd_add_product(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Start admin product creation via /add_product or /mahsulot_qoshish."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await message.answer("🔒 Bu funksiya faqat administratorlar uchun.")
        return

    await state.clear()
    await state.set_state(AdminProductStates.choosing_sale_type)
    await message.answer(
        _start_prompt_text(),
        reply_markup=admin_product_sale_type_kb(),
    )


@router.callback_query(StateFilter("*"), AdminProductCallback.filter(F.action == "start"))
async def cb_start_add_product(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Start admin product creation from the My Account admin panel."""
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("🔒 Faqat administratorlar uchun!", show_alert=True)
        return

    await state.clear()
    await state.set_state(AdminProductStates.choosing_sale_type)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            _start_prompt_text(),
            reply_markup=admin_product_sale_type_kb(),
        )


@router.callback_query(
    AdminProductStates.choosing_sale_type,
    AdminProductCallback.filter(F.action == "sale_type"),
)
async def cb_choose_sale_type(
    callback: CallbackQuery,
    callback_data: AdminProductCallback,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Step 1/7: Save READY or PREORDER and ask for product name."""
    if not _is_admin(callback.from_user.id, settings):
        await state.clear()
        await callback.answer("🔒 Faqat administratorlar uchun!", show_alert=True)
        return

    sale_type = normalize_sale_type(callback_data.value)
    await state.update_data(sale_type=sale_type)
    await state.set_state(AdminProductStates.entering_name)
    await callback.answer(f"Tanlandi: {sale_type}")

    if callback.message:
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await callback.message.answer(
            "➕ <b>Yangi mahsulot qo‘shish (2/7)</b>\n\n"
            f"🏷 <b>Tur:</b> {html.escape(format_sale_type(sale_type))}\n\n"
            "Endi mahsulot <b>nomini</b> kiriting (masalan: <code>Ayollar sumkasi</code>):",
            reply_markup=cancel_kb(),
        )


@router.message(
    AdminProductStates.choosing_sale_type,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def remind_sale_type_choice(message: Message) -> None:
    """Remind admin to pick READY or PREORDER via the inline buttons."""
    await message.answer(
        "⚠️ Iltimos, avval quyidagi tugmalardan mahsulot turini tanlang "
        "(yoki /cancel yozing):",
        reply_markup=admin_product_sale_type_kb(),
    )


@router.message(
    AdminProductStates.entering_name,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_product_name(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Step 2/7: Validate product name and ask for category."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 120:
        await message.answer(
            "⚠️ Mahsulot nomi 2 dan 120 belgigacha bo‘lishi kerak. Qaytadan kiriting:",
            reply_markup=cancel_kb(),
        )
        return

    await state.update_data(name=name)
    await state.set_state(AdminProductStates.entering_category)
    await message.answer(
        "➕ <b>Yangi mahsulot qo‘shish (3/7)</b>\n\n"
        f"🛍 <b>Nomi:</b> {html.escape(name)}\n\n"
        "Mahsulot <b>kategoriyasini</b> kiriting (masalan: <code>Sumkalar</code>, "
        "<code>Oyoq kiyim</code>).\n"
        "<i>O‘tkazib yuborish uchun <code>-</code> yozing (standart: Umumiy).</i>",
        reply_markup=cancel_kb(),
    )


@router.message(
    AdminProductStates.entering_category,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_product_category(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Step 3/7: Save category and ask for price."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    raw = (message.text or "").strip()
    category = "Umumiy" if raw.lower() in _SKIP_TOKENS or not raw else raw[:60]

    await state.update_data(category=category)
    await state.set_state(AdminProductStates.entering_price)
    await message.answer(
        "➕ <b>Yangi mahsulot qo‘shish (4/7)</b>\n\n"
        f"📂 <b>Kategoriya:</b> {html.escape(category)}\n\n"
        "Mahsulot <b>narxini</b> raqamda kiriting (masalan: <code>250000</code>):",
        reply_markup=cancel_kb(),
    )


@router.message(
    AdminProductStates.entering_price,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_product_price(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Step 4/7: Validate numeric price and ask for stock (READY) or ETA (PREORDER)."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    price = _parse_price(message.text or "")
    if price is None:
        await message.answer(
            "⚠️ Narx noto‘g‘ri kiritildi. Iltimos, 0 dan katta raqam kiriting "
            "(masalan: <code>250000</code>):",
            reply_markup=cancel_kb(),
        )
        return

    data = await state.get_data()
    sale_type = normalize_sale_type(str(data.get("sale_type", "READY")))
    await state.update_data(price=price)
    await state.set_state(AdminProductStates.entering_stock_or_eta)

    if sale_type == "PREORDER":
        await message.answer(
            "➕ <b>Yangi mahsulot qo‘shish (5/7)</b>\n\n"
            "🇨🇳 Xitoydan <b>yetib kelish muddatini</b> kiriting "
            "(masalan: <code>10-15 kun</code>).\n"
            "<i>O‘tkazib yuborish uchun <code>-</code> yozing.</i>",
            reply_markup=cancel_kb(),
        )
    else:
        await message.answer(
            "➕ <b>Yangi mahsulot qo‘shish (5/7)</b>\n\n"
            "📦 Omborda mavjud <b>sonini</b> (butun son) kiriting "
            "(masalan: <code>10</code>):",
            reply_markup=cancel_kb(),
        )


@router.message(
    AdminProductStates.entering_stock_or_eta,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_stock_or_eta(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Step 5/7: Save stock (READY) or ETA (PREORDER) and ask for description."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    data = await state.get_data()
    sale_type = normalize_sale_type(str(data.get("sale_type", "READY")))
    raw = (message.text or "").strip()

    if sale_type == "PREORDER":
        eta_days = "" if raw.lower() in _SKIP_TOKENS else raw[:60]
        await state.update_data(stock=0, eta_days=eta_days)
    else:
        cleaned_qty = raw.replace(" ", "").replace("dona", "").strip()
        try:
            qty = int(cleaned_qty)
        except ValueError:
            qty = -1
        if qty < 1:
            await message.answer(
                "⚠️ Iltimos, 1 yoki undan katta butun son kiriting (masalan: <code>10</code>):",
                reply_markup=cancel_kb(),
            )
            return
        await state.update_data(stock=qty, eta_days="")

    await state.set_state(AdminProductStates.entering_description)
    await message.answer(
        "➕ <b>Yangi mahsulot qo‘shish (6/7)</b>\n\n"
        "📝 Mahsulot haqida <b>qisqa tavsif</b> yozing "
        "(material, o‘lcham, rang va h.k.).\n"
        "<i>O‘tkazib yuborish uchun <code>-</code> yozing.</i>",
        reply_markup=cancel_kb(),
    )


@router.message(
    AdminProductStates.entering_description,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def receive_product_description(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Step 6/7: Save description and prompt for product photo."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    raw = (message.text or "").strip()
    description = "" if raw.lower() in _SKIP_TOKENS else raw[:500]

    await state.update_data(description=description)
    await state.set_state(AdminProductStates.uploading_photo)
    await message.answer(
        "➕ <b>Yangi mahsulot qo‘shish (7/7)</b>\n\n"
        "📷 Endi mahsulotning <b>rasmini</b> (Photo) yuboring.\n"
        "Agar hozircha rasmsiz saqlamoqchi bo‘lsangiz, pastdagi tugmani bosing:",
        reply_markup=admin_product_skip_photo_kb(),
    )


async def _persist_product(
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    image_file_id: str,
) -> Product:
    data = await state.get_data()
    name = str(data.get("name", "")).strip()
    if not name:
        raise GoogleSheetsError("Mahsulot ma’lumotlari topilmadi. Qaytadan boshlang.")

    return await sheets_service.add_product(
        name=name,
        category=str(data.get("category", "Umumiy")),
        price=float(data.get("price", 0)),
        sale_type=str(data.get("sale_type", "READY")),
        stock=int(data.get("stock", 0)),
        eta_days=str(data.get("eta_days", "")),
        description=str(data.get("description", "")),
        image_file_id=image_file_id,
    )


@router.message(AdminProductStates.uploading_photo, F.photo)
async def receive_new_product_photo(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Step 7/7 (with photo): Save product + Telegram file_id into Google Sheets."""
    user_id = message.from_user.id if message.from_user else None
    if not _is_admin(user_id, settings):
        await state.clear()
        await message.answer("🔒 Ruxsat yo‘q.", reply_markup=main_menu_kb())
        return

    assert message.photo
    file_id = message.photo[-1].file_id

    try:
        product = await _persist_product(state, sheets_service, image_file_id=file_id)
    except GoogleSheetsError as exc:
        logger.error("Yangi mahsulotni saqlashda Sheets xatosi: %s", exc)
        await state.clear()
        await message.answer(
            "⚠️ Mahsulotni Google Sheets’ga saqlab bo‘lmadi:\n"
            f"<code>{html.escape(str(exc))}</code>\n\n"
            "Iltimos, birozdan so‘ng qayta urinib ko‘ring.",
            reply_markup=main_menu_kb(is_admin=True),
        )
        return
    except Exception:
        logger.exception("Yangi mahsulotni saqlashda kutilmagan xato")
        await state.clear()
        await message.answer(
            "⚠️ Mahsulotni saqlashda kutilmagan texnik xatolik yuz berdi.",
            reply_markup=main_menu_kb(is_admin=True),
        )
        return

    await state.clear()
    await message.answer_photo(
        photo=file_id,
        caption=_format_created_product_summary(product),
        reply_markup=main_menu_kb(is_admin=True),
    )


@router.callback_query(
    AdminProductStates.uploading_photo,
    AdminProductCallback.filter(F.action == "skip_photo"),
)
async def cb_skip_new_product_photo(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Step 7/7 (without photo): Save product into Google Sheets without image_file_id."""
    if not _is_admin(callback.from_user.id, settings):
        await state.clear()
        await callback.answer("🔒 Faqat administratorlar uchun!", show_alert=True)
        return

    await callback.answer("Saqlanmoqda...")

    try:
        product = await _persist_product(state, sheets_service, image_file_id="")
    except GoogleSheetsError as exc:
        logger.error("Rasmsiz mahsulotni saqlashda Sheets xatosi: %s", exc)
        await state.clear()
        if callback.message:
            await callback.message.answer(
                "⚠️ Mahsulotni Google Sheets’ga saqlab bo‘lmadi:\n"
                f"<code>{html.escape(str(exc))}</code>",
                reply_markup=main_menu_kb(is_admin=True),
            )
        return
    except Exception:
        logger.exception("Rasmsiz mahsulotni saqlashda kutilmagan xato")
        await state.clear()
        if callback.message:
            await callback.message.answer(
                "⚠️ Mahsulotni saqlashda kutilmagan texnik xatolik yuz berdi.",
                reply_markup=main_menu_kb(is_admin=True),
            )
        return

    await state.clear()
    if callback.message:
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await callback.message.answer(
            _format_created_product_summary(product),
            reply_markup=main_menu_kb(is_admin=True),
        )


@router.message(
    AdminProductStates.uploading_photo,
    F.text,
    ~F.text.in_(MAIN_MENU_BUTTONS),
)
async def remind_upload_photo_or_skip(message: Message) -> None:
    """Prompt admin to send a photo or press Skip Photo."""
    await message.answer(
        "⚠️ Iltimos, mahsulotning <b>rasmini</b> (Photo) yuboring yoki "
        "<b>«⏭ Rasmsiz saqlash»</b> tugmasini bosing (bekor qilish: /cancel):",
        reply_markup=admin_product_skip_photo_kb(),
    )


@router.callback_query(
    StateFilter("*"),
    AdminProductCallback.filter(F.action.in_({"sale_type", "skip_photo"})),
)
async def cb_stale_admin_product_action(
    callback: CallbackQuery,
    settings: Settings,
) -> None:
    """Gracefully handle stale inline buttons after bot restart or state reset."""
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("🔒 Faqat administratorlar uchun!", show_alert=True)
        return
    await callback.answer(
        "⌛ Sessiya yangilangan. Iltimos, /add_product ni qaytadan boshlang.",
        show_alert=True,
    )
