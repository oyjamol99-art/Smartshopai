"""Full READY + PREORDER Cart, Payment Checkout, Stock Check, and Admin Order Management."""

from __future__ import annotations

import html
import logging
import re

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from config import Settings
from keyboards.inline import (
    CartCallback,
    OrderCallback,
    OrderStatusCallback,
    PaymentCallback,
    admin_order_status_kb,
    admin_orders_list_kb,
    cart_empty_kb,
    cart_kb,
    order_final_confirm_kb,
    order_product_select_kb,
    order_quantity_kb,
    payment_method_kb,
    product_detail_kb,
    products_empty_kb,
)
from keyboards.menu_texts import BTN_ADMIN_ORDERS, BTN_PLACE_ORDER, MAIN_MENU_BUTTONS
from keyboards.reply import cancel_kb, full_name_kb, main_menu_kb, phone_request_kb
from services.cart_service import CartService
from services.google_sheets import (
    GoogleSheetsError,
    GoogleSheetsService,
    InsufficientStockError,
    SheetsNotConfiguredError,
)
from services.models import (
    ORDER_STATUSES,
    CartItem,
    OrderItemRecord,
    OrderRecord,
    format_amount,
    format_order_status,
    format_order_type,
    format_payment_method,
    format_payment_status,
)
from states.forms import OrderStates

logger = logging.getLogger(__name__)
router = Router(name="orders")

PHONE_REGEX = re.compile(r"^\+?\d[\d\s\-()]{7,18}$")


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------
async def _edit_or_replace_text(
    message: Message,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Safely display text even when transitioning from a photo message."""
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


def _render_cart(
    user_id: int,
    cart_service: CartService,
    default_currency: str = "so'm",
) -> tuple[str, InlineKeyboardMarkup]:
    items = cart_service.get_items(user_id)
    if not items:
        return (
            "🧺 <b>Savatingiz hozircha bo‘sh</b>\n\n"
            "Buyurtma rasmiylashtirish uchun avval <b>Mavjud (READY)</b> yoki "
            "<b>Xitoydan oldindan buyurtma (PREORDER)</b> katalogidan mahsulot qo‘shing.",
            cart_empty_kb(),
        )

    lines = [
        "🧺 <b>Sizning savatingiz</b>",
        f"🏷 <b>Buyurtma turi:</b> {html.escape(format_order_type(cart_service.order_type(user_id)))}",
        "",
    ]
    for idx, item in enumerate(items, start=1):
        badge = "🇨🇳 PREORDER" if item.is_preorder else "✅ READY"
        lines.append(
            f"{idx}. <b>{html.escape(item.product_name)}</b> <i>({badge})</i>\n"
            f"   {item.quantity} dona × {html.escape(item.formatted_unit_price)} = "
            f"<b>{html.escape(item.formatted_subtotal)}</b>"
        )
    lines.extend(
        [
            "",
            f"📦 <b>Jami mahsulotlar soni:</b> {cart_service.total_quantity(user_id)} dona",
            f"💰 <b>Umumiy narx:</b> {html.escape(cart_service.formatted_total(user_id, default_currency))}",
            "",
            "Miqdorni o‘zgartirishingiz yoki <b>«✅ Buyurtmani rasmiylashtirish»</b> tugmasini bosishingiz mumkin:",
        ]
    )
    return "\n".join(lines), cart_kb(items)


def _render_checkout_summary(
    *,
    full_name: str,
    phone: str,
    address: str,
    payment_method: str,
    order_type: str,
    items: list[CartItem],
    currency: str,
    settings: Settings,
) -> str:
    total_qty = sum(i.quantity for i in items)
    total_price = round(sum(i.subtotal for i in items), 2)
    payment_status = "pending_verification" if payment_method == "card" else "unpaid"

    lines = [
        "📋 <b>Buyurtmani tasdiqlang</b>",
        "",
        f"🏷 <b>Buyurtma turi:</b> {html.escape(format_order_type(order_type))}",
        f"👤 <b>Ism-familiya:</b> {html.escape(full_name)}",
        f"📱 <b>Telefon raqami:</b> {html.escape(phone)}",
        f"📍 <b>Yetkazib berish manzili:</b> {html.escape(address)}",
        f"💳 <b>To‘lov turi:</b> {html.escape(format_payment_method(payment_method))}",
        f"💼 <b>To‘lov holati:</b> {html.escape(format_payment_status(payment_status))}",
        "",
        "🛒 <b>Buyurtma tarkibi:</b>",
    ]
    for idx, item in enumerate(items, start=1):
        badge = "🇨🇳 PREORDER" if item.is_preorder else "✅ READY"
        lines.append(
            f"{idx}. {html.escape(item.product_name)} ({badge}) × {item.quantity} dona — "
            f"{html.escape(item.formatted_subtotal)}"
        )

    lines.extend(
        [
            "",
            f"📦 <b>Jami mahsulotlar soni:</b> {total_qty} dona",
            f"💰 <b>Umumiy summa:</b> {html.escape(format_amount(total_price, currency))}",
        ]
    )

    if payment_method == "card":
        card_info = ""
        if settings.payment_card_number:
            holder = f" ({html.escape(settings.payment_card_holder)})" if settings.payment_card_holder else ""
            card_info = f"\n💳 Karta raqami: <code>{html.escape(settings.payment_card_number)}</code>{holder}"
        lines.append(
            "\nℹ️ <i>Karta orqali to‘lov administrator tekshiruvidan so‘ng «paid» deb tasdiqlanadi.</i>"
            + card_info
        )

    lines.append("\nBarcha ma’lumotlar to‘g‘ri bo‘lsa, <b>«✅ Buyurtmani tasdiqlash»</b> tugmasini bosing.")
    return "\n".join(lines)


def _render_order_card(
    order: OrderRecord,
    items: list[OrderItemRecord] | None = None,
    heading: str = "📦 Buyurtma ma’lumotlari",
) -> str:
    username_part = f" ({html.escape(order.username)})" if order.username else ""
    lines = [
        f"<b>{heading}</b>",
        "",
        f"🆔 <b>Buyurtma ID:</b> <code>{html.escape(order.order_id)}</code>",
        f"🕒 <b>Sana:</b> {html.escape(order.created_at)}",
        f"🏷 <b>Turi:</b> {html.escape(format_order_type(order.order_type))}",
        f"📌 <b>Holat:</b> {html.escape(format_order_status(order.status, order.order_type))}",
        f"💳 <b>To‘lov turi:</b> {html.escape(format_payment_method(order.payment_method))}",
        f"💼 <b>To‘lov holati:</b> {html.escape(format_payment_status(order.payment_status))}",
        "",
        f"👤 <b>Mijoz:</b> {html.escape(order.customer_name)}{username_part}",
        f"📱 <b>Telefon:</b> {html.escape(order.phone)}",
        f"📍 <b>Manzil:</b> {html.escape(order.display_address)}",
        "",
        "🛍 <b>Buyurtma tarkibi:</b>",
    ]

    if items:
        for idx, oi in enumerate(items, start=1):
            badge = "🇨🇳 PREORDER" if oi.is_preorder else "✅ READY"
            lines.append(
                f"{idx}. {html.escape(oi.product_name)} ({badge}) × {oi.quantity} dona — "
                f"{html.escape(oi.formatted_subtotal)}"
            )
    else:
        lines.append(f"• {html.escape(order.product_name)} ({order.quantity} dona)")

    lines.extend(
        [
            "",
            f"📦 <b>Jami soni:</b> {order.quantity} dona",
            f"💰 <b>Umumiy narx:</b> {html.escape(order.formatted_total)}",
        ]
    )
    return "\n".join(lines)


async def _render_order_catalog(
    sheets_service: GoogleSheetsService,
    page: int = 0,
    cart_count: int = 0,
    sale_type: str = "ALL",
) -> tuple[str, InlineKeyboardMarkup, bool]:
    filter_type = sale_type if sale_type in {"READY", "PREORDER"} else None
    try:
        products = [
            p
            for p in await sheets_service.get_active_products(sale_type=filter_type)
            if p.in_stock
        ]
    except SheetsNotConfiguredError:
        return (
            "🛒 <b>Buyurtma berish</b>\n\n"
            "⚠️ Google Sheets integratsiyasi hali sozlanmagan.",
            products_empty_kb(),
            False,
        )
    except GoogleSheetsError as exc:
        return (
            f"🛒 <b>Buyurtma berish</b>\n\n⚠️ {html.escape(str(exc))}",
            products_empty_kb(),
            False,
        )

    if not products:
        return (
            "🛒 <b>Buyurtma berish</b>\n\n"
            "📦 Ushbu bo‘limda hozircha buyurtma qilish mumkin bo‘lgan mahsulotlar yo‘q.",
            products_empty_kb(sale_type=sale_type),
            False,
        )

    return (
        "🛒 <b>Buyurtma berish</b>\n\n"
        "Savatga qo‘shish yoki buyurtma qilish uchun mahsulotni tanlang:",
        order_product_select_kb(products, page=page, cart_count=cart_count, sale_type=sale_type),
        True,
    )


# ---------------------------------------------------------------------------
# Entry points: Place Order button & /savat command
# ---------------------------------------------------------------------------
@router.message(StateFilter("*"), Command("savat", "cart"))
async def cmd_open_cart(
    message: Message,
    state: FSMContext,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Open the customer's shopping cart via /savat or /cart."""
    await state.clear()
    if message.from_user is None:
        return
    text, markup = _render_cart(message.from_user.id, cart_service, settings.default_currency)
    await message.answer(text, reply_markup=markup)


@router.message(StateFilter("*"), F.text == BTN_PLACE_ORDER)
async def start_order_flow(
    message: Message,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Open Cart directly if items exist, otherwise show orderable products."""
    await state.clear()
    user_id = message.from_user.id if message.from_user else 0
    if user_id and not cart_service.is_empty(user_id):
        text, markup = _render_cart(user_id, cart_service, settings.default_currency)
        await message.answer(text, reply_markup=markup)
        return

    text, markup, has_products = await _render_order_catalog(
        sheets_service, page=0, cart_count=0, sale_type="READY"
    )
    if has_products:
        await state.set_state(OrderStates.choosing_product)
    await message.answer(text, reply_markup=markup)


# ---------------------------------------------------------------------------
# Shopping Cart inline handlers
# ---------------------------------------------------------------------------
@router.callback_query(StateFilter("*"), CartCallback.filter(F.action == "view"))
async def cb_cart_view(
    callback: CallbackQuery,
    state: FSMContext,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Display the interactive shopping cart."""
    await state.clear()
    text, markup = _render_cart(callback.from_user.id, cart_service, settings.default_currency)
    if callback.message:
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)
    await callback.answer()


@router.callback_query(StateFilter("*"), CartCallback.filter(F.action == "add"))
async def cb_cart_add(
    callback: CallbackQuery,
    callback_data: CartCallback,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Add 1 unit of a real READY or PREORDER product into the cart."""
    try:
        product = await sheets_service.get_product_by_id(callback_data.product_id)
    except GoogleSheetsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    if product is None or not product.in_stock:
        await callback.answer("Bu mahsulot hozircha mavjud emas.", show_alert=True)
        return

    ok, msg, _ = cart_service.add_product(callback.from_user.id, product, quantity=1)
    await callback.answer(msg, show_alert=not ok)

    if ok and callback.message:
        new_markup = product_detail_kb(
            product_id=product.id,
            page=0,
            in_stock=product.in_stock,
            cart_count=cart_service.total_quantity(callback.from_user.id),
            sale_type=callback_data.sale_type or "ALL",
        )
        try:
            await callback.message.edit_reply_markup(reply_markup=new_markup)
        except TelegramBadRequest:
            pass


@router.callback_query(StateFilter("*"), CartCallback.filter(F.action == "inc"))
async def cb_cart_inc(
    callback: CallbackQuery,
    callback_data: CartCallback,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Increase quantity of an item in the cart (stock checked for READY)."""
    max_stock: int | None = None
    try:
        product = await sheets_service.get_product_by_id(callback_data.product_id)
        if product is not None and product.is_ready:
            max_stock = product.stock
    except GoogleSheetsError:
        pass

    ok, msg = cart_service.increment(
        callback.from_user.id, callback_data.product_id, max_stock=max_stock
    )
    await callback.answer(msg, show_alert=not ok)
    if ok and callback.message:
        text, markup = _render_cart(callback.from_user.id, cart_service, settings.default_currency)
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)


@router.callback_query(StateFilter("*"), CartCallback.filter(F.action == "dec"))
async def cb_cart_dec(
    callback: CallbackQuery,
    callback_data: CartCallback,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Decrease quantity of an item in the cart."""
    ok, msg = cart_service.decrement(callback.from_user.id, callback_data.product_id)
    await callback.answer(msg)
    if ok and callback.message:
        text, markup = _render_cart(callback.from_user.id, cart_service, settings.default_currency)
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)


@router.callback_query(StateFilter("*"), CartCallback.filter(F.action == "remove"))
async def cb_cart_remove(
    callback: CallbackQuery,
    callback_data: CartCallback,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Remove an item completely from the cart."""
    cart_service.remove_item(callback.from_user.id, callback_data.product_id)
    await callback.answer("Mahsulot savatdan olib tashlandi.")
    if callback.message:
        text, markup = _render_cart(callback.from_user.id, cart_service, settings.default_currency)
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)


@router.callback_query(StateFilter("*"), CartCallback.filter(F.action == "clear"))
async def cb_cart_clear(
    callback: CallbackQuery,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Clear all items from the user's cart."""
    cart_service.clear(callback.from_user.id)
    await callback.answer("Savat tozalandi.")
    if callback.message:
        text, markup = _render_cart(callback.from_user.id, cart_service, settings.default_currency)
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)


# ---------------------------------------------------------------------------
# Product selection & quantity stepper (Place Order picker)
# ---------------------------------------------------------------------------
@router.callback_query(StateFilter("*"), OrderCallback.filter(F.action.in_({"start", "refresh"})))
async def cb_order_catalog(
    callback: CallbackQuery,
    callback_data: OrderCallback,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Paginate, filter, or refresh orderable products."""
    cart_count = cart_service.total_quantity(callback.from_user.id)
    text, markup, has_products = await _render_order_catalog(
        sheets_service,
        page=callback_data.page,
        cart_count=cart_count,
        sale_type=callback_data.sale_type or "ALL",
    )
    if has_products:
        await state.set_state(OrderStates.choosing_product)
    if callback.message:
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)
    await callback.answer()


@router.callback_query(StateFilter("*"), OrderCallback.filter(F.action == "select"))
async def cb_select_product(
    callback: CallbackQuery,
    callback_data: OrderCallback,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
) -> None:
    """Select a READY or PREORDER product and ask for quantity via inline stepper."""
    try:
        product = await sheets_service.get_product_by_id(callback_data.product_id)
    except GoogleSheetsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    if product is None or not product.in_stock:
        await callback.answer("Bu mahsulot hozircha mavjud emas.", show_alert=True)
        return

    max_stock = 999 if product.is_preorder else product.stock
    await state.set_state(OrderStates.choosing_quantity)
    await state.update_data(
        product_id=product.id,
        product_name=product.name,
        unit_price=product.price,
        currency=product.currency,
        max_stock=max_stock,
        sale_type=product.sale_type,
        quantity=1,
    )

    stock_line = (
        f"🇨🇳 <b>Oldindan buyurtma:</b> {html.escape(product.eta_days or 'Xitoydan')}"
        if product.is_preorder
        else f"📦 <b>Omborda:</b> {product.stock} dona"
    )
    text = (
        f"🛒 <b>Buyurtma miqdorini tanlang</b>\n\n"
        f"🛍 <b>Mahsulot:</b> {html.escape(product.name)}\n"
        f"💰 <b>Narxi:</b> {html.escape(product.formatted_price)}\n"
        f"{stock_line}\n"
        f"🧮 <b>Jami:</b> {html.escape(product.formatted_price)}"
    )
    qty_markup = order_quantity_kb(product.id, quantity=1)
    if callback.message:
        if callback.message.photo:
            try:
                await callback.message.edit_caption(caption=text, reply_markup=qty_markup)
            except TelegramBadRequest:
                await _edit_or_replace_text(callback.message, text, reply_markup=qty_markup)
        elif product.resolved_image:
            try:
                await callback.message.answer_photo(
                    photo=product.resolved_image,
                    caption=text,
                    reply_markup=qty_markup,
                )
                try:
                    await callback.message.delete()
                except TelegramBadRequest:
                    pass
            except TelegramBadRequest as exc:
                logger.warning("Buyurtma rasmini yuborib bo‘lmadi (%s): %s", product.id, exc)
                await _edit_or_replace_text(callback.message, text, reply_markup=qty_markup)
        else:
            await _edit_or_replace_text(callback.message, text, reply_markup=qty_markup)
    await callback.answer()


@router.callback_query(OrderCallback.filter(F.action.in_({"qty_inc", "qty_dec"})))
async def cb_change_quantity(
    callback: CallbackQuery,
    callback_data: OrderCallback,
    state: FSMContext,
) -> None:
    """Increment or decrement selected quantity."""
    data = await state.get_data()
    if not data.get("product_id"):
        await callback.answer("Buyurtma sessiyasi topilmadi. Qaytadan boshlang.", show_alert=True)
        return

    quantity = int(data.get("quantity", 1))
    max_stock = int(data.get("max_stock", 1))

    if callback_data.action == "qty_inc":
        if quantity >= max_stock:
            await callback.answer(f"Maksimal miqdor: {max_stock} dona.", show_alert=True)
            return
        quantity += 1
    else:
        if quantity <= 1:
            await callback.answer("Minimal miqdor — 1 dona.")
            return
        quantity -= 1

    await state.update_data(quantity=quantity)
    unit_price = float(data["unit_price"])
    currency = str(data["currency"])
    total = format_amount(unit_price * quantity, currency)
    is_preorder = str(data.get("sale_type", "READY")).upper() == "PREORDER"
    stock_line = "🇨🇳 <b>Turi:</b> Oldindan buyurtma (PREORDER)" if is_preorder else f"📦 <b>Omborda:</b> {max_stock} dona"

    text = (
        f"🛒 <b>Buyurtma miqdorini tanlang</b>\n\n"
        f"🛍 <b>Mahsulot:</b> {html.escape(str(data['product_name']))}\n"
        f"💰 <b>Bir dona narxi:</b> {html.escape(format_amount(unit_price, currency))}\n"
        f"{stock_line}\n"
        f"🧮 <b>Jami ({quantity} dona):</b> {html.escape(total)}"
    )
    qty_markup = order_quantity_kb(str(data["product_id"]), quantity=quantity)
    if callback.message:
        if callback.message.photo:
            try:
                await callback.message.edit_caption(caption=text, reply_markup=qty_markup)
            except TelegramBadRequest as exc:
                if "message is not modified" not in str(exc).lower():
                    raise
        else:
            await _edit_or_replace_text(callback.message, text, reply_markup=qty_markup)
    await callback.answer()


@router.callback_query(OrderCallback.filter(F.action == "add_to_cart"))
async def cb_stepper_add_to_cart(
    callback: CallbackQuery,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Add stepper item into cart and show Cart."""
    data = await state.get_data()
    product_id = str(data.get("product_id", ""))
    quantity = int(data.get("quantity", 1))
    if not product_id:
        await callback.answer("Mahsulot ma’lumoti topilmadi.", show_alert=True)
        return

    try:
        product = await sheets_service.get_product_by_id(product_id)
    except GoogleSheetsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    if product is None or not product.in_stock:
        await callback.answer("Mahsulot mavjud emas.", show_alert=True)
        return

    ok, msg, _ = cart_service.add_product(callback.from_user.id, product, quantity=quantity)
    await state.clear()
    await callback.answer(msg, show_alert=not ok)
    if callback.message:
        text, markup = _render_cart(callback.from_user.id, cart_service, settings.default_currency)
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)


@router.callback_query(OrderCallback.filter(F.action == "confirm"))
async def cb_stepper_direct_checkout(
    callback: CallbackQuery,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Add stepper item to cart and immediately begin full checkout."""
    data = await state.get_data()
    product_id = str(data.get("product_id", ""))
    quantity = int(data.get("quantity", 1))
    if not product_id:
        await callback.answer("Buyurtma ma’lumoti topilmadi.", show_alert=True)
        return

    try:
        product = await sheets_service.get_product_by_id(product_id)
    except GoogleSheetsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    if product is None or not product.in_stock:
        await callback.answer("Mahsulot mavjud emas.", show_alert=True)
        return

    ok, msg, _ = cart_service.add_product(callback.from_user.id, product, quantity=quantity)
    if not ok:
        await callback.answer(msg, show_alert=True)
        return

    await state.clear()
    await state.set_state(OrderStates.entering_full_name)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📝 <b>Buyurtmani rasmiylashtirish (1/4)</b>\n\n"
            "👤 Ism va familiyangizni kiriting:",
            reply_markup=full_name_kb(callback.from_user.full_name),
        )


@router.callback_query(OrderCallback.filter(F.action == "noop"))
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()


# ---------------------------------------------------------------------------
# Full Checkout FSM: Name -> Phone -> Address -> Payment -> Confirm -> Sheets
# ---------------------------------------------------------------------------
@router.callback_query(StateFilter("*"), CartCallback.filter(F.action == "checkout"))
async def cb_start_checkout(
    callback: CallbackQuery,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
) -> None:
    """Start checkout from Cart's 'Buyurtmani rasmiylashtirish' button."""
    items = cart_service.get_items(callback.from_user.id)
    if not items:
        await callback.answer("Savatingiz bo‘sh!", show_alert=True)
        return

    # Validate READY items against live stock (PREORDER items are not blocked by local stock)
    ready_items = [item for item in items if not item.is_preorder]
    if ready_items:
        try:
            products = await sheets_service.get_active_products()
            by_id = {p.id: p for p in products}
        except GoogleSheetsError as exc:
            await callback.answer(str(exc), show_alert=True)
            return

        for item in ready_items:
            live = by_id.get(item.product_id)
            if live is None or live.stock < item.quantity:
                avail = live.stock if live else 0
                await callback.answer(
                    f"«{item.product_name}» omborda yetarli emas (mavjud: {avail} dona).",
                    show_alert=True,
                )
                return

    await state.clear()
    await state.set_state(OrderStates.entering_full_name)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "📝 <b>Buyurtmani rasmiylashtirish (1/4)</b>\n\n"
            "👤 Ism va familiyangizni kiriting:",
            reply_markup=full_name_kb(callback.from_user.full_name),
        )


@router.message(OrderStates.entering_full_name, F.text, ~F.text.in_(MAIN_MENU_BUTTONS))
async def receive_full_name(message: Message, state: FSMContext) -> None:
    """Step 1/4: Capture customer's full name."""
    full_name = (message.text or "").strip()
    if len(full_name) < 2:
        await message.answer(
            "⚠️ Iltimos, ism va familiyangizni to‘liqroq kiriting.",
            reply_markup=full_name_kb(message.from_user.full_name if message.from_user else None),
        )
        return

    await state.update_data(customer_name=full_name)
    await state.set_state(OrderStates.entering_phone)
    await message.answer(
        "📝 <b>Buyurtmani rasmiylashtirish (2/4)</b>\n\n"
        "📱 Aloqa uchun telefon raqamingizni yuboring "
        "(pastdagi tugmani bosing yoki <code>+998901234567</code> ko‘rinishida yozing):",
        reply_markup=phone_request_kb(),
    )


@router.message(OrderStates.entering_phone, F.contact)
async def receive_contact_phone(message: Message, state: FSMContext) -> None:
    """Step 2/4: Accept phone number shared via Telegram contact button."""
    assert message.contact is not None
    phone = message.contact.phone_number
    if not phone.startswith("+"):
        phone = f"+{phone}"
    await state.update_data(phone=phone)
    await state.set_state(OrderStates.entering_address)
    await message.answer(
        "📝 <b>Buyurtmani rasmiylashtirish (3/4)</b>\n\n"
        "📍 Yetkazib berish manzilini kiriting (shahar/tuman, ko‘cha, uy va mo‘ljal):",
        reply_markup=cancel_kb(),
    )


@router.message(OrderStates.entering_phone, F.text, ~F.text.in_(MAIN_MENU_BUTTONS))
async def receive_text_phone(message: Message, state: FSMContext) -> None:
    """Step 2/4: Accept phone number typed as text."""
    phone = (message.text or "").strip()
    if not PHONE_REGEX.match(phone):
        await message.answer(
            "⚠️ Iltimos, to‘g‘ri telefon raqamini kiriting (masalan: <code>+998901234567</code>) "
            "yoki pastdagi <b>«📱 Telefon raqamni yuborish»</b> tugmasini bosing.",
            reply_markup=phone_request_kb(),
        )
        return

    await state.update_data(phone=phone)
    await state.set_state(OrderStates.entering_address)
    await message.answer(
        "📝 <b>Buyurtmani rasmiylashtirish (3/4)</b>\n\n"
        "📍 Yetkazib berish manzilini kiriting (shahar/tuman, ko‘cha, uy va mo‘ljal):",
        reply_markup=cancel_kb(),
    )


@router.message(OrderStates.entering_address, F.text, ~F.text.in_(MAIN_MENU_BUTTONS))
async def receive_delivery_address(
    message: Message,
    state: FSMContext,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Step 3/4: Capture delivery address and ask for payment method."""
    address = (message.text or "").strip()
    if len(address) < 4:
        await message.answer(
            "⚠️ Iltimos, yetkazib berish manzilini aniqroq kiriting (kamida 4 ta belgi).",
            reply_markup=cancel_kb(),
        )
        return

    user_id = message.from_user.id if message.from_user else 0
    if cart_service.is_empty(user_id):
        await state.clear()
        await message.answer(
            "⚠️ Savatingiz bo‘shab qolgan. Iltimos, qaytadan mahsulot tanlang.",
            reply_markup=main_menu_kb(is_admin=_is_admin(user_id, settings)),
        )
        return

    await state.update_data(address=address)
    await state.set_state(OrderStates.choosing_payment)
    await message.answer(
        "📝 <b>Buyurtmani rasmiylashtirish (4/4)</b>\n\n"
        "💳 To‘lov turini tanlang:",
        reply_markup=payment_method_kb(),
    )


@router.callback_query(OrderStates.choosing_payment, PaymentCallback.filter())
async def cb_choose_payment_method(
    callback: CallbackQuery,
    callback_data: PaymentCallback,
    state: FSMContext,
    cart_service: CartService,
    settings: Settings,
) -> None:
    """Step 4/4: Store payment method (cash/card) and show full order confirmation summary."""
    user_id = callback.from_user.id
    items = cart_service.get_items(user_id)
    if not items:
        await state.clear()
        await callback.answer("Savatingiz bo‘sh!", show_alert=True)
        return

    payment_method = callback_data.method if callback_data.method in {"cash", "card"} else "cash"
    await state.update_data(payment_method=payment_method)
    await state.set_state(OrderStates.confirming)

    data = await state.get_data()
    summary = _render_checkout_summary(
        full_name=str(data.get("customer_name", "")),
        phone=str(data.get("phone", "")),
        address=str(data.get("address", "")),
        payment_method=payment_method,
        order_type=cart_service.order_type(user_id),
        items=items,
        currency=cart_service.currency(user_id, settings.default_currency),
        settings=settings,
    )
    if callback.message:
        await _edit_or_replace_text(callback.message, summary, reply_markup=order_final_confirm_kb())
    await callback.answer()


@router.callback_query(OrderStates.confirming, OrderCallback.filter(F.action == "submit"))
async def cb_submit_order(
    callback: CallbackQuery,
    state: FSMContext,
    sheets_service: GoogleSheetsService,
    cart_service: CartService,
    settings: Settings,
    bot: Bot,
) -> None:
    """Save confirmed order into Google Sheets `Orders` + `OrderItems` and notify customer & admins."""
    user = callback.from_user
    data = await state.get_data()
    items = cart_service.get_items(user.id)
    if not items:
        await state.clear()
        await callback.answer("Savatingiz bo‘sh!", show_alert=True)
        return

    customer_name = str(data.get("customer_name") or user.full_name).strip()
    phone = str(data.get("phone", "")).strip()
    address = str(data.get("address", "")).strip()
    payment_method = str(data.get("payment_method", "cash")).strip().lower()

    # Pre-check READY items stock and persist to Google Sheets BEFORE confirming to customer
    logger.info(
        "Order submit requested: user_id=%s items=%d payment=%s",
        user.id,
        len(items),
        payment_method,
    )
    ready_items = [item for item in items if not item.is_preorder]
    try:
        if ready_items:
            live_products = await sheets_service.get_active_products()
            by_id = {p.id: p for p in live_products}
            for item in ready_items:
                live = by_id.get(item.product_id)
                if live is None or live.stock < item.quantity:
                    avail = live.stock if live else 0
                    await callback.answer(
                        f"«{item.product_name}» omborda yetarli emas (mavjud: {avail} dona).",
                        show_alert=True,
                    )
                    return

        order, order_items = await sheets_service.create_cart_order(
            user_id=user.id,
            username=f"@{user.username}" if user.username else "",
            customer_name=customer_name,
            phone=phone,
            address=address,
            items=items,
            payment_method=payment_method,
        )
    except GoogleSheetsError as exc:
        logger.error("Order save failed (GoogleSheetsError) user_id=%s: %s", user.id, exc)
        await callback.answer("Buyurtma Google Sheets’ga saqlanmadi!", show_alert=True)
        if callback.message:
            await callback.message.answer(
                "❌ <b>Buyurtmani saqlashda xatolik yuz berdi.</b>\n"
                f"Sabab: <code>{html.escape(str(exc))}</code>\n\n"
                "Buyurtma qabul qilinmadi. Iltimos, birozdan so‘ng qayta urinib ko‘ring.",
                reply_markup=main_menu_kb(is_admin=_is_admin(user.id, settings)),
            )
        return
    except Exception:
        logger.exception("Unexpected error while saving order for user_id=%s", user.id)
        await callback.answer("Buyurtmani saqlashda kutilmagan xatolik!", show_alert=True)
        if callback.message:
            await callback.message.answer(
                "❌ <b>Buyurtmani saqlashda kutilmagan xatolik yuz berdi.</b>\n"
                "Buyurtma qabul qilinmadi. Iltimos, qaytadan urinib ko‘ring.",
                reply_markup=main_menu_kb(is_admin=_is_admin(user.id, settings)),
            )
        return

    logger.info("Order confirmed and saved: order_id=%s user_id=%s", order.order_id, user.id)

    # Keep Users sheet synced with customer's phone number
    await sheets_service.register_user_if_needed(
        user_id=user.id,
        full_name=customer_name,
        username=user.username or "",
        phone=phone,
    )

    cart_service.clear(user.id)
    await state.clear()
    await callback.answer("Buyurtma qabul qilindi!")

    # Customer confirmation message
    extra_note = (
        "\n\n💳 <i>Karta to‘lovingiz administrator tomonidan tekshirilgach tasdiqlanadi.</i>"
        if order.payment_method == "card"
        else ""
    )
    customer_msg = (
        _render_order_card(
            order,
            items=order_items,
            heading="✅ Buyurtmangiz qabul qilindi!",
        )
        + extra_note
        + "\n\n🔔 Buyurtma holati o‘zgarganda (yoki mahsulot yetib kelganda) "
        "sizga avtomatik xabar yuboriladi."
    )
    if callback.message:
        await _edit_or_replace_text(callback.message, customer_msg)
        await callback.message.answer(
            "🏠 Asosiy menyu:",
            reply_markup=main_menu_kb(is_admin=_is_admin(user.id, settings)),
        )

    # Admin notification with Confirm / Reject / Payment Verify / Status buttons
    if settings.admin_ids:
        admin_text = _render_order_card(
            order,
            items=order_items,
            heading="🆕 Yangi buyurtma kelib tushdi!",
        )
        status_kb = admin_order_status_kb(order, include_back=False)
        for admin_id in settings.admin_ids:
            try:
                await bot.send_message(admin_id, admin_text, reply_markup=status_kb)
            except Exception:
                logger.warning("Adminga (%s) buyurtma xabarini yuborib bo‘lmadi", admin_id)


@router.callback_query(StateFilter("*"), PaymentCallback.filter())
async def cb_stale_payment_choice(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle stale payment button clicks after a bot restart or cleared state."""
    await state.clear()
    await callback.answer(
        "Buyurtma sessiyasi eskirgan. Iltimos, «🛒 Buyurtma berish» orqali qaytadan boshlang.",
        show_alert=True,
    )


@router.callback_query(StateFilter("*"), OrderCallback.filter(F.action == "submit"))
async def cb_stale_order_submit(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle stale confirm button clicks when checkout session expired."""
    await state.clear()
    await callback.answer(
        "Buyurtma sessiyasi eskirgan. Iltimos, «🛒 Buyurtma berish» orqali qaytadan boshlang.",
        show_alert=True,
    )


@router.callback_query(StateFilter("*"), OrderCallback.filter(F.action == "cancel"))
async def cb_cancel_order(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    """Cancel the current checkout flow."""
    await state.clear()
    await callback.answer("Buyurtma jarayoni bekor qilindi.")
    if callback.message:
        await _edit_or_replace_text(callback.message, "❌ Buyurtma jarayoni bekor qilindi.")
        await callback.message.answer(
            "🏠 Asosiy menyu:",
            reply_markup=main_menu_kb(is_admin=_is_admin(callback.from_user.id, settings)),
        )


# ---------------------------------------------------------------------------
# Admin Order Management: Confirm (with READY stock check), Reject, Payment, 7 Statuses
# ---------------------------------------------------------------------------
def _is_admin(user_id: int, settings: Settings) -> bool:
    return user_id in settings.admin_ids


async def _render_admin_orders_list(
    sheets_service: GoogleSheetsService,
    status_filter: str = "all",
    page: int = 0,
) -> tuple[str, InlineKeyboardMarkup]:
    try:
        all_orders = list(reversed(await sheets_service.get_all_orders()))
    except GoogleSheetsError as exc:
        return (
            f"🛠 <b>Buyurtmalarni boshqarish</b>\n\n⚠️ {html.escape(str(exc))}",
            admin_orders_list_kb([], status_filter=status_filter, page=0),
        )

    if status_filter != "all":
        filtered = [o for o in all_orders if o.normalized_status == status_filter.lower()]
    else:
        filtered = all_orders

    filter_title = (
        "Barchasi" if status_filter == "all" else format_order_status(status_filter)
    )
    header = (
        "🛠 <b>Buyurtmalarni boshqarish</b>\n\n"
        f"🔎 <b>Filtr:</b> {html.escape(filter_title)}\n"
        f"📦 <b>Topilgan buyurtmalar:</b> {len(filtered)} ta\n\n"
        "Tasdiqlash, to‘lovni belgilash yoki holatni o‘zgartirish uchun buyurtmani tanlang:"
    )
    return header, admin_orders_list_kb(filtered, status_filter=status_filter, page=page)


@router.message(StateFilter("*"), Command("orders"))
@router.message(StateFilter("*"), F.text == BTN_ADMIN_ORDERS)
async def cmd_admin_orders(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Admin command to inspect and manage all orders."""
    await state.clear()
    user_id = message.from_user.id if message.from_user else 0
    if not _is_admin(user_id, settings):
        await message.answer(
            "🔒 Bu bo‘lim faqat administratorlar uchun.\n"
            f"Sizning Telegram ID raqamingiz: <code>{user_id}</code>"
        )
        return

    text, markup = await _render_admin_orders_list(sheets_service, status_filter="all", page=0)
    await message.answer(text, reply_markup=markup)


@router.callback_query(StateFilter("*"), OrderStatusCallback.filter(F.action == "list"))
async def cb_admin_orders_list(
    callback: CallbackQuery,
    callback_data: OrderStatusCallback,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Filter or paginate the admin orders list."""
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Faqat administratorlar uchun!", show_alert=True)
        return

    text, markup = await _render_admin_orders_list(
        sheets_service,
        status_filter=callback_data.status or "all",
        page=callback_data.page,
    )
    if callback.message:
        await _edit_or_replace_text(callback.message, text, reply_markup=markup)
    await callback.answer()


@router.callback_query(StateFilter("*"), OrderStatusCallback.filter(F.action == "view"))
async def cb_admin_order_view(
    callback: CallbackQuery,
    callback_data: OrderStatusCallback,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Display full order details (including OrderItems) with admin controls."""
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Faqat administratorlar uchun!", show_alert=True)
        return

    try:
        order = await sheets_service.get_order_by_id(callback_data.order_id)
        items = await sheets_service.get_order_items(callback_data.order_id) if order else []
    except GoogleSheetsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    if order is None:
        await callback.answer("Buyurtma topilmadi.", show_alert=True)
        return

    if callback.message:
        await _edit_or_replace_text(
            callback.message,
            _render_order_card(order, items=items, heading="🛠 Buyurtmani boshqarish"),
            reply_markup=admin_order_status_kb(order, include_back=True),
        )
    await callback.answer()


@router.callback_query(StateFilter("*"), OrderStatusCallback.filter(F.action == "pay_confirm"))
async def cb_admin_confirm_payment(
    callback: CallbackQuery,
    callback_data: OrderStatusCallback,
    settings: Settings,
    sheets_service: GoogleSheetsService,
    bot: Bot,
) -> None:
    """Explicit admin approval to mark card or cash payment as `paid`."""
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Faqat administratorlar uchun!", show_alert=True)
        return

    try:
        updated_order = await sheets_service.update_payment_status(callback_data.order_id, "paid")
        items = await sheets_service.get_order_items(callback_data.order_id)
    except GoogleSheetsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    if callback.message:
        await _edit_or_replace_text(
            callback.message,
            _render_order_card(updated_order, items=items, heading="✅ To‘lov tasdiqlandi (paid)"),
            reply_markup=admin_order_status_kb(updated_order, include_back=True),
        )
    await callback.answer("To‘lov «paid» deb tasdiqlandi!")

    if updated_order.user_id:
        method_txt = "Karta to‘lovingiz" if updated_order.payment_method == "card" else "To‘lovingiz"
        try:
            await bot.send_message(
                updated_order.user_id,
                f"✅ <b>{method_txt} tasdiqlandi!</b>\n\n"
                f"🆔 <b>Buyurtma ID:</b> <code>{html.escape(updated_order.order_id)}</code>\n"
                f"💰 <b>Summa:</b> {html.escape(updated_order.formatted_total)}\n"
                f"💼 <b>To‘lov holati:</b> {html.escape(format_payment_status(updated_order.payment_status))}",
            )
        except Exception:
            logger.warning("Mijozga to‘lov tasdig‘ini yuborib bo‘lmadi (%s)", updated_order.user_id)


@router.callback_query(StateFilter("*"), OrderStatusCallback.filter(F.action == "set"))
async def cb_admin_set_status(
    callback: CallbackQuery,
    callback_data: OrderStatusCallback,
    settings: Settings,
    sheets_service: GoogleSheetsService,
    bot: Bot,
) -> None:
    """Update order status with READY stock check on confirmation and customer alerts (incl. arrived)."""
    if not _is_admin(callback.from_user.id, settings):
        await callback.answer("Faqat administratorlar uchun!", show_alert=True)
        return

    new_status = (callback_data.status or "").strip().lower()
    if new_status not in ORDER_STATUSES:
        await callback.answer("Noto‘g‘ri holat.", show_alert=True)
        return

    stock_warning = ""
    try:
        if new_status == "confirmed":
            updated_order, stock_ok = await sheets_service.confirm_order_and_check_stock(
                callback_data.order_id
            )
            if not stock_ok:
                stock_warning = "\n\n⚠️ <i>Ombordagi qoldiq yangilanishida ogohlantirish chiqdi.</i>"
        else:
            updated_order = await sheets_service.update_order_status(
                order_id=callback_data.order_id,
                new_status=new_status,
            )
        items = await sheets_service.get_order_items(callback_data.order_id)
    except InsufficientStockError as exc:
        await callback.answer(str(exc)[:200], show_alert=True)
        return
    except GoogleSheetsError as exc:
        await callback.answer(str(exc)[:200], show_alert=True)
        return

    if callback.message:
        await _edit_or_replace_text(
            callback.message,
            _render_order_card(
                updated_order,
                items=items,
                heading="🛠 Buyurtma holati yangilandi",
            )
            + stock_warning,
            reply_markup=admin_order_status_kb(updated_order, include_back=True),
        )
    await callback.answer(f"Holat yangilandi: {new_status}")

    # Notify customer — with special prominent alert when product arrives (`arrived`)
    if updated_order.user_id:
        if new_status == "arrived":
            customer_notice = (
                "🎉 <b>Xushxabar! Buyurtmangizdagi mahsulot yetib keldi!</b>\n\n"
                f"🆔 <b>Buyurtma ID:</b> <code>{html.escape(updated_order.order_id)}</code>\n"
                f"📌 <b>Holat:</b> {html.escape(format_order_status(new_status, updated_order.order_type))}\n"
                f"🛍 <b>Tarkib:</b> {html.escape(updated_order.product_name)}\n"
                f"📍 <b>Manzil:</b> {html.escape(updated_order.display_address)}\n"
                f"💰 <b>Summa:</b> {html.escape(updated_order.formatted_total)}\n\n"
                "Operatorimiz yetkazib berish vaqtini kelishish uchun tez orada siz bilan bog‘lanadi."
            )
        elif new_status == "cancelled":
            customer_notice = (
                "❌ <b>Buyurtmangiz bekor qilindi</b>\n\n"
                f"🆔 <b>Buyurtma ID:</b> <code>{html.escape(updated_order.order_id)}</code>\n"
                f"🛍 <b>Tarkib:</b> {html.escape(updated_order.product_name)}\n"
                "Savollaringiz bo‘lsa, «🆘 Yordam va qo‘llab-quvvatlash» bo‘limidan murojaat qiling."
            )
        else:
            customer_notice = (
                "🔔 <b>Buyurtmangiz holati yangilandi!</b>\n\n"
                f"🆔 <b>Buyurtma ID:</b> <code>{html.escape(updated_order.order_id)}</code>\n"
                f"📌 <b>Yangi holat:</b> {html.escape(format_order_status(new_status, updated_order.order_type))}\n"
                f"🛍 <b>Tarkib:</b> {html.escape(updated_order.product_name)}\n"
                f"💰 <b>Summa:</b> {html.escape(updated_order.formatted_total)}"
            )
        try:
            await bot.send_message(updated_order.user_id, customer_notice)
        except Exception:
            logger.warning(
                "Mijozga (%s) holat o‘zgarishini yuborib bo‘lmadi", updated_order.user_id
            )
