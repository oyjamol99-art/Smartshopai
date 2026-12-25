"""Products catalog handlers supporting separate READY & PREORDER catalogs + photos."""

from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from keyboards.inline import (
    ProductCallback,
    catalog_type_menu_kb,
    product_detail_kb,
    products_empty_kb,
    products_list_kb,
)
from keyboards.menu_texts import BTN_PRODUCTS
from services.cart_service import CartService
from services.google_sheets import (
    GoogleSheetsError,
    GoogleSheetsService,
    SheetsNotConfiguredError,
)
from services.models import Product, format_sale_type

logger = logging.getLogger(__name__)
router = Router(name="products")

PAGE_SIZE = 6
MAX_CAPTION_LENGTH = 1020

CATALOG_TITLES = {
    "READY": "✅ Mavjud mahsulotlar (READY)",
    "PREORDER": "🇨🇳 Xitoydan oldindan buyurtma (PREORDER)",
    "ALL": "📦 Barcha mahsulotlar katalogi",
}


def _render_product_card(product: Product) -> str:
    if product.is_preorder:
        eta = product.eta_days or "Xitoydan yetkazib berish muddati kelishiladi"
        availability = f"🇨🇳 Oldindan buyurtma — <i>{html.escape(eta)}</i>"
    else:
        availability = (
            f"✅ Omborda {product.stock} dona mavjud"
            if product.stock > 0
            else "❌ Hozircha tugagan"
        )

    description = (
        html.escape(product.description)
        if product.description
        else "Tavsif Google Sheets jadvalida kiritilmagan."
    )
    text = (
        f"🛍 <b>{html.escape(product.name)}</b>\n\n"
        f"🏷 <b>Sotuv turi:</b> {html.escape(format_sale_type(product.sale_type))}\n"
        f"📂 <b>Kategoriya:</b> {html.escape(product.category)}\n"
        f"💰 <b>Narxi:</b> {html.escape(product.formatted_price)}\n"
        f"📦 <b>Holati:</b> {availability}\n"
        f"🆔 <b>Mahsulot kodi:</b> <code>{html.escape(product.id)}</code>\n\n"
        f"📝 <b>Tavsif:</b>\n{description}"
    )
    if len(text) > MAX_CAPTION_LENGTH:
        text = text[: MAX_CAPTION_LENGTH - 3] + "..."
    return text


async def _edit_or_replace_text(
    message: Message,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Safely update a message to text even if the current message is a photo."""
    if message.photo:
        try:
            await message.delete()
        except TelegramBadRequest:
            pass
        await message.answer(text, reply_markup=reply_markup)
        return

    try:
        await message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


async def _load_catalog_menu(
    sheets_service: GoogleSheetsService,
    cart_count: int = 0,
) -> tuple[str, InlineKeyboardMarkup]:
    try:
        products = await sheets_service.get_active_products()
    except SheetsNotConfiguredError:
        return (
            "🛍 <b>Mahsulotlar katalogi</b>\n\n"
            "⚠️ Google Sheets integratsiyasi hali sozlanmagan.",
            products_empty_kb(),
        )
    except GoogleSheetsError as exc:
        return (
            f"🛍 <b>Mahsulotlar katalogi</b>\n\n⚠️ {html.escape(str(exc))}",
            products_empty_kb(),
        )

    ready_count = sum(1 for p in products if p.is_ready)
    preorder_count = sum(1 for p in products if p.is_preorder)

    text = (
        "🛍 <b>Mahsulotlar katalogi</b>\n\n"
        "Kerakli katalog turini tanlang:\n"
        f"• ✅ <b>Mavjud mahsulotlar (READY):</b> {ready_count} ta — qo‘limizda tayyor\n"
        f"• 🇨🇳 <b>Oldindan buyurtma (PREORDER):</b> {preorder_count} ta — Xitoydan olib kelinadi"
    )
    return text, catalog_type_menu_kb(
        ready_count=ready_count,
        preorder_count=preorder_count,
        cart_count=cart_count,
    )


async def _load_products_view(
    sheets_service: GoogleSheetsService,
    page: int = 0,
    sale_type: str = "ALL",
    cart_count: int = 0,
) -> tuple[str, InlineKeyboardMarkup]:
    """Fetch real products from Google Sheets filtered by READY / PREORDER / ALL."""
    filter_type = sale_type if sale_type in {"READY", "PREORDER"} else None
    try:
        products = await sheets_service.get_active_products(sale_type=filter_type)
    except SheetsNotConfiguredError:
        return (
            "🛍 <b>Mahsulotlar katalogi</b>\n\n"
            "⚠️ Google Sheets integratsiyasi hali sozlanmagan.",
            products_empty_kb(sale_type=sale_type),
        )
    except GoogleSheetsError as exc:
        return (
            f"🛍 <b>Mahsulotlar katalogi</b>\n\n⚠️ {html.escape(str(exc))}",
            products_empty_kb(sale_type=sale_type),
        )

    title = CATALOG_TITLES.get(sale_type, CATALOG_TITLES["ALL"])
    if not products:
        hint = (
            "<code>Products</code> jadvalida <code>sale_type = PREORDER</code> qilib mahsulot qo‘shing."
            if sale_type == "PREORDER"
            else "<code>Products</code> jadvalida faol mahsulotlar qo‘shing."
        )
        return (
            f"<b>{title}</b>\n\n"
            "📦 Hozircha ushbu bo‘limda faol mahsulotlar mavjud emas.\n"
            f"{hint}",
            products_empty_kb(sale_type=sale_type),
        )

    total_pages = max(1, (len(products) + PAGE_SIZE - 1) // PAGE_SIZE)
    safe_page = max(0, min(page, total_pages - 1))
    text = (
        f"<b>{title}</b>\n\n"
        f"Jami mahsulotlar: <b>{len(products)} ta</b> "
        f"(sahifa {safe_page + 1}/{total_pages})\n"
        "Batafsil ma’lumot, rasm va savatga qo‘shish uchun mahsulotni tanlang:"
    )
    return text, products_list_kb(
        products,
        page=safe_page,
        page_size=PAGE_SIZE,
        sale_type=sale_type,
        cart_count=cart_count,
    )


@router.message(StateFilter("*"), F.text == BTN_PRODUCTS)
async def open_products(
    message: Message,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Open the READY / PREORDER catalog selector."""
    await state.clear()
    cart_count = cart_service.total_quantity(message.from_user.id) if message.from_user else 0
    text, markup = await _load_catalog_menu(sheets_service, cart_count=cart_count)
    await message.answer(text, reply_markup=markup)


@router.callback_query(StateFilter("*"), ProductCallback.filter(F.action == "menu"))
async def cb_catalog_menu(
    callback: CallbackQuery,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Show or refresh the READY / PREORDER catalog type menu."""
    cart_count = cart_service.total_quantity(callback.from_user.id)
    text, markup = await _load_catalog_menu(sheets_service, cart_count=cart_count)
    if callback.message:
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)
    await callback.answer("Yangilandi")


@router.callback_query(StateFilter("*"), ProductCallback.filter(F.action.in_({"list", "refresh"})))
async def cb_products_list(
    callback: CallbackQuery,
    callback_data: ProductCallback,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Show, paginate, switch tab (READY/PREORDER/ALL), or refresh products list."""
    cart_count = cart_service.total_quantity(callback.from_user.id)
    text, markup = await _load_products_view(
        sheets_service,
        page=callback_data.page,
        sale_type=callback_data.sale_type or "ALL",
        cart_count=cart_count,
    )
    if callback.message:
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)
    await callback.answer("Yangilandi" if callback_data.action == "refresh" else None)


@router.callback_query(StateFilter("*"), ProductCallback.filter(F.action == "view"))
async def cb_product_detail(
    callback: CallbackQuery,
    callback_data: ProductCallback,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Display a selected product card with its Telegram file_id / URL image when available."""
    try:
        product = await sheets_service.get_product_by_id(callback_data.product_id)
    except GoogleSheetsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    if product is None:
        await callback.answer("Mahsulot topilmadi yoki faol emas.", show_alert=True)
        return

    caption = _render_product_card(product)
    cart_count = cart_service.total_quantity(callback.from_user.id)
    markup = product_detail_kb(
        product_id=product.id,
        page=callback_data.page,
        in_stock=product.in_stock,
        cart_count=cart_count,
        sale_type=callback_data.sale_type or "ALL",
    )

    if callback.message:
        image_source = product.resolved_image
        if image_source:
            try:
                await callback.message.answer_photo(
                    photo=image_source,
                    caption=caption,
                    reply_markup=markup,
                )
                try:
                    await callback.message.delete()
                except TelegramBadRequest:
                    pass
                await callback.answer()
                return
            except TelegramBadRequest as exc:
                logger.warning(
                    "Mahsulot rasmini yuborib bo‘lmadi (%s): %s", product.id, exc
                )

        await _edit_or_replace_text(callback.message, caption, reply_markup=markup)
    await callback.answer()


@router.message(
    StateFilter("*"),
    F.photo,
    F.caption.func(lambda c: bool(c) and c.strip().lower() in {"/rasm", "/img", "/photo"}),
)
async def get_photo_file_id(message: Message) -> None:
    """Return the Telegram file_id of a sent photo."""
    assert message.photo
    file_id = message.photo[-1].file_id
    await message.answer(
        "🖼 <b>Rasm kodi (file_id) tayyor!</b>\n\n"
        "Quyidagi kodni nusxalab <code>Products → image_file_id</code> ustuniga joylashtirishingiz "
        "yoki <code>/upload_photo</code> buyrug‘idan foydalanishingiz mumkin:\n\n"
        f"<code>{html.escape(file_id)}</code>"
    )
